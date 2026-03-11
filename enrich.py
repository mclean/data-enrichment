"""Data Enrichment Agent — CLI Entry Point"""
import argparse
import logging
import os
import sys
import time
from datetime import datetime, timezone

import pandas as pd
from tqdm import tqdm

from config import Config
from src.schema_detector import SchemaDetector
from src.pipeline import EnrichmentPipeline
from src.models import ContactRecord
from src.utils.io import read_input_file, write_enriched_file
from src.dedup import detect_duplicates

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger("enrich")


def process_file(input_path: str, enriched_dir: str, config: Config, cache_path: str = "cache.db", export_filter: str = "all") -> dict:
    logger.info(f"Processing: {input_path}")
    start_time = time.time()

    df = read_input_file(input_path)
    total_rows = len(df)
    logger.info(f"Loaded {total_rows} rows, {len(df.columns)} columns")

    detector = SchemaDetector()
    schema = detector.detect(df)
    logger.info(f"Schema: {schema.schema_type.value} | Mapped fields: {list(schema.field_map.keys())}")

    # Detect duplicates before enrichment
    email_col = schema.field_map.get("email")
    phone_col = schema.field_map.get("phone")
    df = detect_duplicates(df, email_col=email_col, phone_col=phone_col)

    pipeline = EnrichmentPipeline(config, cache_path=cache_path)
    stats = pipeline.get_stats()
    logger.info(f"Enrichers loaded: {stats['enricher_names']}")

    # Build all records first
    records = []
    for idx, row in df.iterrows():
        records.append(ContactRecord(original_data=row.to_dict(), row_index=int(idx)))

    # Process in concurrent batches
    max_workers = config.max_concurrency
    batch_size = max_workers * 2  # Process in chunks for progress tracking
    enriched_records = []

    with tqdm(total=total_rows, desc=f"Enriching {os.path.basename(input_path)}", unit="rows") as pbar:
        for i in range(0, len(records), batch_size):
            batch = records[i:i + batch_size]
            batch_results = pipeline.process_records_batch(batch, schema, max_workers=max_workers)
            enriched_records.extend(batch_results)
            pbar.update(len(batch))

    # Build output rows from enriched records
    enriched_rows = []
    enrichment_counts: dict[str, int] = {}
    confidence_sum = 0.0
    review_count = 0

    for enriched_record in enriched_records:
        out_row = dict(enriched_record.original_data)

        for field, result in enriched_record.enrichments.items():
            if result.value:
                out_row[f"enriched_{field}"] = result.value
                out_row[f"{field}_confidence"] = result.final_confidence()
                out_row[f"{field}_source"] = ", ".join(s.source for s in result.scores)
                enrichment_counts[field] = enrichment_counts.get(field, 0) + 1

        flags = enriched_record.review_flags()
        out_row["review_flags"] = "; ".join(flags) if flags else ""
        out_row["overall_confidence"] = round(enriched_record.overall_confidence(), 1)

        # Confidence tier for easy filtering
        oc = enriched_record.overall_confidence()
        if oc >= 70:
            out_row["confidence_tier"] = "High"
        elif oc >= 40:
            out_row["confidence_tier"] = "Medium"
        else:
            out_row["confidence_tier"] = "Low"

        # Compact enrichment summary
        summary_parts = []
        for field, result in enriched_record.enrichments.items():
            if result.value:
                summary_parts.append(f"{field}:{result.final_confidence()}")
        out_row["enrichment_summary"] = " ".join(summary_parts) if summary_parts else ""

        out_row["enrichment_timestamp"] = datetime.now(timezone.utc).isoformat()

        confidence_sum += enriched_record.overall_confidence()
        if flags:
            review_count += 1

        enriched_rows.append(out_row)


    enriched_df = pd.DataFrame(enriched_rows)

    if export_filter == "high":
        enriched_df = enriched_df[enriched_df["overall_confidence"] >= 70]
    elif export_filter == "review":
        enriched_df = enriched_df[enriched_df["review_flags"].astype(str).str.len() > 0]

    basename = os.path.splitext(os.path.basename(input_path))[0]
    output_path = os.path.join(enriched_dir, f"{basename}_enriched.csv")
    write_enriched_file(enriched_df, output_path)

    elapsed = time.time() - start_time
    avg_confidence = confidence_sum / total_rows if total_rows > 0 else 0

    run_stats = {
        "file": os.path.basename(input_path),
        "total_rows": total_rows,
        "enrichment_rates": {f: f"{(c / total_rows) * 100:.1f}%" for f, c in enrichment_counts.items()},
        "avg_confidence": round(avg_confidence, 1),
        "review_flagged": review_count,
        "elapsed_seconds": round(elapsed, 1),
        "duplicates_found": sum(1 for _, r in df.iterrows() if r.get("duplicate_of", "")),
        "output_file": output_path,
    }
    pipeline.close()
    return run_stats


def print_summary(all_stats: list[dict]) -> None:
    print("\n" + "=" * 60)
    print("  DATA ENRICHMENT — RUN SUMMARY")
    print("=" * 60)

    for stats in all_stats:
        print(f"\n  File: {stats['file']}")
        print(f"  Rows processed: {stats['total_rows']}")
        print(f"  Average confidence: {stats['avg_confidence']}")
        print(f"  Rows flagged for review: {stats['review_flagged']}")
        print(f"  Processing time: {stats['elapsed_seconds']}s")
        print(f"  Output: {stats['output_file']}")
        if stats.get("duplicates_found"):
            print(f"  Potential duplicates: {stats['duplicates_found']}")
        if stats["enrichment_rates"]:
            print("  Enrichment rates:")
            for field, rate in stats["enrichment_rates"].items():
                print(f"    - {field}: {rate}")

    print("\n" + "=" * 60)


def main():
    parser = argparse.ArgumentParser(description="Data Enrichment Agent — Enrich contact and company data from CSV/Excel files.")
    parser.add_argument("--file", type=str, help="Process a specific file (default: all files in Unprocessed/)")
    parser.add_argument("--min-confidence", type=int, help="Minimum confidence threshold (0-100)")
    parser.add_argument("--clear-cache", action="store_true", help="Clear the lookup cache before processing")
    parser.add_argument("--clear-cache-type", type=str, help="Clear cache for a specific enricher (e.g., social_enricher)")
    parser.add_argument("--cache-path", type=str, default="cache.db", help="Path to cache database")
    parser.add_argument("--concurrency", type=int, help="Number of concurrent workers (default from MAX_CONCURRENCY env)")
    parser.add_argument("--verbose", "-v", action="store_true", help="Enable debug logging")
    parser.add_argument("--export-filter", type=str, choices=["all", "high", "review"], default="all",
                        help="Filter output rows: 'high' (confidence>=70), 'review' (has flags), 'all' (default)")
    args = parser.parse_args()

    if args.verbose:
        logging.getLogger().setLevel(logging.DEBUG)

    config = Config.from_env()
    if args.min_confidence is not None:
        config.min_confidence = args.min_confidence
    if args.concurrency is not None:
        config.max_concurrency = args.concurrency

    if args.clear_cache:
        from src.utils.cache import LookupCache
        cache = LookupCache(args.cache_path)
        cache.clear()
        logger.info("Cache cleared.")

    if args.clear_cache_type:
        from src.utils.cache import LookupCache
        cache = LookupCache(args.cache_path)
        count = cache.clear_by_type(args.clear_cache_type)
        logger.info(f"Cleared {count} cache entries for {args.clear_cache_type}")
        cache.close()

    if args.file:
        files = [args.file]
    else:
        unprocessed = config.unprocessed_dir
        if not os.path.isdir(unprocessed):
            logger.error(f"Unprocessed directory not found: {unprocessed}")
            sys.exit(1)
        files = [
            os.path.join(unprocessed, f)
            for f in os.listdir(unprocessed)
            if f.lower().endswith((".csv", ".xlsx", ".xls"))
        ]
        if not files:
            logger.info("No files to process in Unprocessed/")
            return

    logger.info(f"Files to process: {len(files)}")
    all_stats = []

    for filepath in sorted(files):
        try:
            stats = process_file(filepath, config.enriched_dir, config, args.cache_path, export_filter=args.export_filter)
            all_stats.append(stats)
        except Exception as e:
            logger.error(f"Failed to process {filepath}: {e}", exc_info=True)

    print_summary(all_stats)

    if all_stats:
        from src.report import generate_html_report
        report_path = generate_html_report(all_stats, config.enriched_dir)
        logger.info(f"HTML report: {report_path}")


if __name__ == "__main__":
    main()
