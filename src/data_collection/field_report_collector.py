import os
import yaml
import glob
import time
from datetime import datetime
from typing import Dict, Any, List, Set, Optional
from collections import defaultdict

from common.api_client import IFRCAPIClient
from common.utils import save_json, get_date_range, setup_logging, ensure_directory, load_json


class FieldReportCollector:
    """Collector for IFRC field report data, with year-based detailed data collection."""
    
    def __init__(self, config_path: str = None):
        if config_path is None:
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            config_path = os.path.join(project_root, "config.yaml")
        
        with open(config_path, 'r', encoding='utf-8') as file:
            self.config = yaml.safe_load(file)
        
        self.api_client = IFRCAPIClient(config_path)
        self.logger = setup_logging('data_collection')
        
        # Configuration from YAML
        self.historical_years = self.config['data_collection']['historical_years']
        self.batch_size = self.config['data_collection']['batch_size']
        
        # Get project root directory and construct absolute paths
        self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_field_reports'])
        self.raw_events_path = os.path.join(self.project_root, self.config['paths']['raw_events'])
        self.raw_field_reports_filename = self.config['file_names']['raw_field_reports']
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
        
        # Cache for event IDs
        self.valid_event_ids = set()
    
    def load_existing_event_ids(self) -> Set[int]:
        """
        Load event IDs from previously collected event data.
        
        Returns:
            Set of valid event IDs
        """
        self.logger.info("Loading existing event IDs from collected data")
        
        event_ids = set()
        
        # Find all event data files in the events directory
        event_files = glob.glob(os.path.join(self.raw_events_path, "raw_events_*.json"))
        
        if not event_files:
            self.logger.warning("No existing event data files found. Please run event collection first.")
            return event_ids
        
        # Load the most recent event file
        latest_event_file = max(event_files, key=os.path.getmtime)
        self.logger.info(f"Loading event IDs from: {latest_event_file}")
        
        try:
            event_data = load_json(latest_event_file)
            events = event_data.get('events', [])
            
            for event in events:
                event_id = event.get('id')
                if event_id:
                    event_ids.add(event_id)
            
            self.logger.info(f"Loaded {len(event_ids)} event IDs")
            
        except Exception as e:
            self.logger.error(f"Error loading event data: {str(e)}")
        
        return event_ids
    
    def collect_detailed_field_reports(self) -> Dict[str, Any]:
        """
        Collect field reports LIST data (no detail API calls) from IFRC API for the last N years,
        filtered by existing event IDs, and organize by year.
        
        Returns:
            Dictionary containing collected field reports data organized by year
        """
        self.logger.info("=== Starting Field Report LIST Collection ===")
        self.logger.info(f"Collecting field reports list data for last {self.historical_years} years")
        
        # Load valid event IDs
        self.valid_event_ids = self.load_existing_event_ids()
        
        if not self.valid_event_ids:
            self.logger.error("No valid event IDs found. Cannot proceed with field report collection.")
            return {'metadata': {}, 'reports_by_year': {}}
        
        # Get date range for filtering
        start_date, end_date = get_date_range(self.historical_years)
        self.logger.info(f"Collecting field reports from {start_date} to {end_date}")
        
        # Group reports by year as we collect them
        reports_by_year = defaultdict(list)
        offset = 0
        total_processed = 0
        total_matched = 0
        total_detailed_collected = 0
        consecutive_empty_batches = 0
        max_empty_batches = 5
        
        # Progress tracking for saving intermediate results
        last_save_time = time.time()
        save_interval = 300  # Save every 5 minutes
        
        while True:
            # Prepare API parameters for field report list
            params = {
                'limit': self.batch_size,
                'offset': offset,
                'created_at__gte': start_date,
                'created_at__lte': end_date,
                'format': 'json'
            }
            
            try:
                start_time = time.time()
                self.logger.info(f"Fetching field reports batch: offset={offset}, limit={self.batch_size}")
                
                response = self.api_client.get_field_reports(params)
                
                request_time = time.time() - start_time
                self.logger.info(f"API response received in {request_time:.2f} seconds")
                
                # Extract field reports from response
                field_reports = response.get('results', [])
                
                if not field_reports:
                    self.logger.info("No more field reports to fetch")
                    break
                
                # Filter field reports by valid event IDs and collect details immediately
                batch_matches = 0
                batch_detailed = 0
                
                for report in field_reports:
                    # Check if field report is associated with a valid event
                    event_id = report.get('event')
                    
                    # Handle different event field formats
                    if isinstance(event_id, dict):
                        event_id = event_id.get('id')
                    elif isinstance(event_id, int):
                        # event_id is already the ID
                        pass
                    else:
                        # Skip if event_id is None or other unexpected type
                        continue
                    
                    if event_id and event_id in self.valid_event_ids:
                        batch_matches += 1
                        total_matched += 1
                        
                        # Use list data directly (no detail API call)
                        batch_detailed += 1
                        total_detailed_collected += 1
                        
                        # Determine year from created_at
                        created_at = report.get('created_at', '')
                        if created_at:
                            try:
                                year = created_at.split('-')[0]
                            except:
                                year = 'unknown'
                        else:
                            year = 'unknown'
                        
                        # Add list data to year group (no detail API call)
                        reports_by_year[year].append(report)
                        
                        self.logger.debug(f"Collected list report {report['id']} for year {year}")
                
                # Track consecutive empty batches for early exit
                if batch_matches == 0:
                    consecutive_empty_batches += 1
                    self.logger.info(f"No matches in batch (consecutive empty: {consecutive_empty_batches}/{max_empty_batches})")
                else:
                    consecutive_empty_batches = 0
                
                total_processed += len(field_reports)
                
                self.logger.info(f"Batch: processed {len(field_reports)}, matched {batch_matches}. "
                               f"Total: processed {total_processed}, matched {total_matched}")
                
                # Show progress and year distribution
                if reports_by_year:
                    year_stats = {year: len(reports) for year, reports in reports_by_year.items()}
                    self.logger.info(f"Current year distribution: {year_stats}")
                
                # Show overall progress
                if response.get('count'):
                    progress = (offset + len(field_reports)) / response.get('count') * 100
                    self.logger.info(f"Progress: {progress:.1f}% ({offset + len(field_reports)}/{response.get('count')})")
                
                # Save intermediate results every 5 minutes
                current_time = time.time()
                if current_time - last_save_time > save_interval:
                    self.save_intermediate_results(reports_by_year, start_date, end_date)
                    last_save_time = current_time
                
                # Early exit if too many consecutive empty batches
                if consecutive_empty_batches >= max_empty_batches:
                    self.logger.info(f"Stopping early: {max_empty_batches} consecutive batches with no matches")
                    self.logger.info("This likely means we've moved beyond relevant time periods")
                    break
                
                # Check if there are more pages
                if not response.get('next'):
                    self.logger.info("Reached last page")
                    break
                
                offset += self.batch_size
                
            except Exception as e:
                self.logger.error(f"Error fetching field reports at offset {offset}: {str(e)}")
                self.logger.info("Continuing with next batch...")
                offset += self.batch_size
                continue
        
        # Prepare final data structure
        field_reports_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'list_by_year',
                'historical_years': self.historical_years,
                'date_range': {
                    'start': start_date,
                    'end': end_date
                },
                'total_field_reports': total_matched,
                'total_processed': total_processed,
                'total_matched': total_matched,
                'valid_event_ids_count': len(self.valid_event_ids),
                'years_covered': list(reports_by_year.keys()),
                'api_endpoint': self.api_client.base_url + self.api_client.endpoints['field_reports'],
                'data_source': 'list_api_only'
            },
            'reports_by_year': dict(reports_by_year)  # Convert defaultdict to regular dict
        }
        
        self.logger.info(f"=== Field Report LIST Collection Complete ===")
        self.logger.info(f"Total field reports collected: {total_matched}")
        self.logger.info(f"Years covered: {list(reports_by_year.keys())}")
        for year, reports in reports_by_year.items():
            self.logger.info(f"  {year}: {len(reports)} reports")
        
        return field_reports_data
    
    def save_intermediate_results(self, reports_by_year: defaultdict, start_date: str, end_date: str):
        """Save intermediate results during collection for crash recovery."""
        self.logger.info("Saving intermediate results...")
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_filename = f"temp_field_reports_progress_{timestamp}.json"
        temp_file_path = os.path.join(self.raw_data_path, temp_filename)
        
        temp_data = {
            'metadata': {
                'save_type': 'intermediate',
                'save_time': datetime.now().isoformat(),
                'date_range': {'start': start_date, 'end': end_date},
                'years_covered': list(reports_by_year.keys()),
                'total_reports': sum(len(reports) for reports in reports_by_year.values())
            },
            'reports_by_year': dict(reports_by_year)
        }
        
        save_json(temp_data, temp_file_path)
        self.logger.info(f"Intermediate results saved to: {temp_file_path}")
    
    def get_field_report_details(self, field_report_id: int) -> Optional[Dict[str, Any]]:
        """
        Get detailed field report data using the retrieve API.
        
        Args:
            field_report_id: ID of the field report
            
        Returns:
            Detailed field report data or None if failed
        """
        try:
            start_time = time.time()
            
            # Use the field report retrieve endpoint
            endpoint = f"{self.api_client.endpoints['field_reports']}{field_report_id}/"
            detailed_report = self.api_client.make_request(endpoint)
            
            request_time = time.time() - start_time
            self.logger.debug(f"Retrieved detailed data for field report ID: {field_report_id} in {request_time:.2f}s")
            
            return detailed_report
            
        except Exception as e:
            self.logger.warning(f"Failed to get details for field report ID {field_report_id}: {str(e)}")
            return None
    
    def save_field_reports_by_year(self, field_reports_data: Dict[str, Any]) -> List[str]:
        """
        Save detailed field reports data to separate JSON files by year.
        
        Args:
            field_reports_data: Field reports data organized by year
            
        Returns:
            List of paths to saved files
        """
        reports_by_year = field_reports_data.get('reports_by_year', {})
        saved_files = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Save each year's detailed data to separate files
        for year, year_reports in reports_by_year.items():
            filename = f"{self.raw_field_reports_filename}_list_{year}_{timestamp}.json"
            file_path = os.path.join(self.raw_data_path, filename)
            
            # Create year-specific data structure with detailed reports
            year_data = {
                'metadata': {
                    **field_reports_data['metadata'],
                    'year_filter': year,
                    'reports_in_year': len(year_reports),
                    'file_created': datetime.now().isoformat(),
                    'data_type': 'list_field_reports'
                },
                'field_reports': year_reports  # This contains full detailed data
            }
            
            save_json(year_data, file_path)
            saved_files.append(file_path)
            self.logger.info(f"Field reports list for year {year} saved to: {file_path} ({len(year_reports)} reports)")
        
        # Create a summary index file
        index_filename = f"{self.raw_field_reports_filename}_list_index_{timestamp}.json"
        index_file_path = os.path.join(self.raw_data_path, index_filename)
        
        index_data = {
            'metadata': {
                **field_reports_data['metadata'],
                'split_by_year': True,
                'data_type': 'list_field_reports',
                'total_files': len(saved_files),
                'years_covered': list(reports_by_year.keys()),
                'index_created': datetime.now().isoformat()
            },
            'files': [
                {
                    'year': year,
                    'file_path': os.path.basename(file_path),
                    'report_count': len(year_reports),
                    'data_type': 'list_field_reports'
                }
                for year, year_reports, file_path in 
                [(year, reports_by_year[year], file_path) for year, file_path in 
                 zip(reports_by_year.keys(), saved_files)]
            ]
        }
        
        save_json(index_data, index_file_path)
        saved_files.append(index_file_path)
        self.logger.info(f"Index file created: {index_file_path}")
        
        # Clean up any temporary files
        self.cleanup_temp_files()
        
        return saved_files
    
    def cleanup_temp_files(self):
        """Clean up temporary progress files."""
        temp_files = glob.glob(os.path.join(self.raw_data_path, "temp_field_reports_progress_*.json"))
        for temp_file in temp_files:
            try:
                os.remove(temp_file)
                self.logger.info(f"Cleaned up temporary file: {temp_file}")
            except Exception as e:
                self.logger.warning(f"Could not remove temporary file {temp_file}: {str(e)}")
    
    def run_collection(self) -> List[str]:
        """
        Run the complete detailed field report collection process.
        
        Returns:
            List of paths to saved files
        """
        self.logger.info("Starting IFRC Field Report LIST Collection Process")
        
        try:
            # Collect field reports list data organized by year
            field_reports_data = self.collect_detailed_field_reports()
            
            # Save data split by year
            saved_files = self.save_field_reports_by_year(field_reports_data)
            
            self.logger.info(f"Field report collection process completed successfully")
            self.logger.info(f"Files created: {len(saved_files)}")
            for file_path in saved_files:
                self.logger.info(f"  - {os.path.basename(file_path)}")
            
            return saved_files
            
        except Exception as e:
            self.logger.error(f"Error in field report collection process: {str(e)}")
            raise


def main():
    """Main function to run field report collection."""
    collector = FieldReportCollector()
    saved_files = collector.run_collection()
    
    print("Field Report Collection Completed!")
    print(f"Created {len(saved_files)} files:")
    for file_path in saved_files:
        print(f"  - {os.path.basename(file_path)}")


if __name__ == "__main__":
    main()