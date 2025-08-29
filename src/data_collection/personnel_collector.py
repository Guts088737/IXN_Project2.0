import os
import yaml
import glob
import time
from datetime import datetime
from typing import Dict, Any, List, Set, Optional
from collections import defaultdict

from common.api_client import IFRCAPIClient
from common.utils import save_json, get_date_range, setup_logging, ensure_directory, load_json


class PersonnelCollector:
    """Collector for IFRC personnel deployment data from personnel_by_event API."""
    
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
        
        # Create personnel specific path
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_data'], 'personnel')
        self.raw_events_path = os.path.join(self.project_root, self.config['paths']['raw_events'])
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
        
        # Cache for events with their metadata
        self.events_with_metadata = []
    
    def load_events_with_metadata(self) -> List[Dict[str, Any]]:
        """
        Load events with their metadata (including year information) from event data files.
        
        Returns:
            List of events with metadata
        """
        self.logger.info("Loading events with metadata from collected data")
        
        events_with_metadata = []
        
        # Find all event data files in the events directory (excluding index files)
        event_files = glob.glob(os.path.join(self.raw_events_path, "raw_events_2*.json"))
        
        if not event_files:
            self.logger.error("No existing event data files found. Please run event collection first.")
            return events_with_metadata
        
        self.logger.info(f"Found {len(event_files)} event data files to process")
        
        # Load all event files to get complete events with metadata
        total_events_processed = 0
        for event_file in event_files:
            self.logger.info(f"Processing event file: {os.path.basename(event_file)}")
            
            try:
                event_data = load_json(event_file)
                events = event_data.get('events', [])
                file_year = event_data.get('metadata', {}).get('year_filter', 'unknown')
                
                total_events_processed += len(events)
                
                for event in events:
                    event_id = event.get('id')
                    if event_id:
                        # Add year metadata to event
                        event_with_metadata = {
                            'id': event_id,
                            'year': file_year,
                            'disaster_start_date': event.get('disaster_start_date'),
                            'created_at': event.get('created_at'),
                            'name': event.get('name', ''),
                            'countries': event.get('countries', [])
                        }
                        events_with_metadata.append(event_with_metadata)
                
                self.logger.info(f"File {os.path.basename(event_file)}: {len(events)} events loaded")
                
            except Exception as e:
                self.logger.error(f"Error loading event file {event_file}: {str(e)}")
                continue
        
        self.logger.info(f"=== Event Loading Complete ===")
        self.logger.info(f"Total events processed: {total_events_processed}")
        self.logger.info(f"Total events with metadata: {len(events_with_metadata)}")
        
        return events_with_metadata
    
    def collect_personnel_by_events(self) -> Dict[str, Any]:
        """
        Collect personnel data from IFRC API for each event ID, organized by year.
        
        Returns:
            Dictionary containing collected personnel data organized by year
        """
        self.logger.info("=== Starting Personnel Data Collection ===")
        
        # Load events with metadata
        self.events_with_metadata = self.load_events_with_metadata()
        
        if not self.events_with_metadata:
            self.logger.error("No events found. Cannot proceed with personnel collection.")
            return {'metadata': {}, 'personnel_by_year': {}}
        
        self.logger.info(f"Starting personnel collection for {len(self.events_with_metadata)} events")
        
        # Group personnel data by year as we collect them
        personnel_by_year = defaultdict(list)
        total_events_processed = 0
        total_personnel_found = 0
        total_api_calls = 0
        total_failed_calls = 0
        
        # Statistics for analysis
        personnel_stats = {
            'events_with_personnel': 0,
            'events_without_personnel': 0,
            'total_personnel_records': 0
        }
        
        # Progress tracking for saving intermediate results
        last_save_time = time.time()
        save_interval = 300  # Save every 5 minutes
        
        for i, event_metadata in enumerate(self.events_with_metadata, 1):
            event_id = event_metadata['id']
            event_year = event_metadata['year']
            
            try:
                self.logger.info(f"Processing event {i}/{len(self.events_with_metadata)}: ID={event_id}, Year={event_year}")
                
                # Get personnel data for this event
                personnel_data = self.get_personnel_by_event(event_id)
                total_api_calls += 1
                
                if personnel_data:
                    # Check if personnel data contains actual records
                    personnel_results = personnel_data.get('results', [])
                    if personnel_results:
                        personnel_stats['events_with_personnel'] += 1
                        personnel_count = len(personnel_results)
                        total_personnel_found += personnel_count
                        personnel_stats['total_personnel_records'] += personnel_count
                        
                        # Create personnel record with event metadata
                        personnel_record = {
                            'event_id': event_id,
                            'event_metadata': event_metadata,
                            'personnel_data': personnel_data,
                            'personnel_count': personnel_count,
                            'collection_timestamp': datetime.now().isoformat()
                        }
                        
                        # Add to year group
                        personnel_by_year[event_year].append(personnel_record)
                        
                        self.logger.info(f"Found {personnel_count} personnel records for event {event_id}")
                    else:
                        personnel_stats['events_without_personnel'] += 1
                        self.logger.debug(f"No personnel found for event {event_id}")
                else:
                    total_failed_calls += 1
                    personnel_stats['events_without_personnel'] += 1
                    self.logger.debug(f"Failed to get personnel data for event {event_id}")
                
                total_events_processed += 1
                
                # Show progress every 50 events
                if i % 50 == 0:
                    self.logger.info(f"Progress: {i}/{len(self.events_with_metadata)} events processed")
                    self.logger.info(f"  Personnel found: {total_personnel_found} records")
                    self.logger.info(f"  Success rate: {(total_api_calls - total_failed_calls)/total_api_calls*100:.1f}%")
                    
                    # Show current year distribution
                    if personnel_by_year:
                        year_stats = {year: len(records) for year, records in personnel_by_year.items()}
                        self.logger.info(f"  Current year distribution: {year_stats}")
                
                # Save intermediate results every 5 minutes
                current_time = time.time()
                if current_time - last_save_time > save_interval:
                    self.save_intermediate_results(personnel_by_year)
                    last_save_time = current_time
                
                # Small delay to respect rate limits
                time.sleep(0.1)  # 100ms delay between requests
                
            except Exception as e:
                total_failed_calls += 1
                self.logger.error(f"Error processing event {event_id}: {str(e)}")
                continue
        
        # Prepare final data structure
        personnel_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'personnel_by_year',
                'total_events_processed': total_events_processed,
                'total_api_calls': total_api_calls,
                'total_failed_calls': total_failed_calls,
                'success_rate': (total_api_calls - total_failed_calls) / total_api_calls * 100 if total_api_calls > 0 else 0,
                'events_with_personnel': personnel_stats['events_with_personnel'],
                'events_without_personnel': personnel_stats['events_without_personnel'],
                'total_personnel_records': personnel_stats['total_personnel_records'],
                'years_covered': list(personnel_by_year.keys()),
                'api_endpoint_template': 'https://goadmin.ifrc.org/api/v2/personnel_by_event/{event_id}/',
                'data_source': 'personnel_by_event_api'
            },
            'personnel_by_year': dict(personnel_by_year)  # Convert defaultdict to regular dict
        }
        
        self.logger.info(f"=== Personnel Data Collection Complete ===")
        self.logger.info(f"Personnel数据统计:")
        self.logger.info(f"  总事件数: {total_events_processed}")
        self.logger.info(f"  API调用成功率: {personnel_data['metadata']['success_rate']:.1f}%")
        self.logger.info(f"  有人员信息的事件: {personnel_stats['events_with_personnel']}")
        self.logger.info(f"  无人员信息的事件: {personnel_stats['events_without_personnel']}")
        self.logger.info(f"  总人员记录数: {personnel_stats['total_personnel_records']}")
        self.logger.info(f"Years covered: {list(personnel_by_year.keys())}")
        for year, records in personnel_by_year.items():
            total_personnel_in_year = sum(record['personnel_count'] for record in records)
            self.logger.info(f"  {year}: {len(records)} events with personnel, {total_personnel_in_year} total personnel")
        
        return personnel_data
    
    def save_intermediate_results(self, personnel_by_year: defaultdict):
        """Save intermediate results during collection for crash recovery."""
        self.logger.info("Saving intermediate personnel results...")
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_filename = f"temp_personnel_progress_{timestamp}.json"
        temp_file_path = os.path.join(self.raw_data_path, temp_filename)
        
        temp_data = {
            'metadata': {
                'save_type': 'intermediate',
                'save_time': datetime.now().isoformat(),
                'years_covered': list(personnel_by_year.keys()),
                'total_events_with_personnel': sum(len(records) for records in personnel_by_year.values())
            },
            'personnel_by_year': dict(personnel_by_year)
        }
        
        save_json(temp_data, temp_file_path)
        self.logger.info(f"Intermediate results saved to: {temp_file_path}")
    
    def get_personnel_by_event(self, event_id: int) -> Optional[Dict[str, Any]]:
        """
        Get personnel data for a specific event using the personnel_by_event API.
        
        Args:
            event_id: ID of the event
            
        Returns:
            Personnel data for the event or None if failed
        """
        try:
            start_time = time.time()
            
            # Use the personnel_by_event endpoint
            endpoint = f"/personnel_by_event/{event_id}/"
            personnel_data = self.api_client.make_request(endpoint)
            
            request_time = time.time() - start_time
            self.logger.debug(f"Retrieved personnel data for event {event_id} in {request_time:.2f}s")
            
            return personnel_data
            
        except Exception as e:
            error_msg = str(e)
            if "401" in error_msg or "Unauthorized" in error_msg:
                self.logger.warning(f"Authentication failed for event {event_id} - possibly invalid token")
            elif "404" in error_msg:
                self.logger.debug(f"No personnel found for event {event_id} (404)")
            else:
                self.logger.warning(f"Failed to get personnel for event {event_id}: {error_msg}")
            return None
    
    def save_personnel_by_year(self, personnel_data: Dict[str, Any]) -> List[str]:
        """
        Save personnel data to separate JSON files by year.
        
        Args:
            personnel_data: Personnel data organized by year
            
        Returns:
            List of paths to saved files
        """
        personnel_by_year = personnel_data.get('personnel_by_year', {})
        saved_files = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Save each year's data to separate files
        for year, year_records in personnel_by_year.items():
            filename = f"raw_personnel_by_event_{year}_{timestamp}.json"
            file_path = os.path.join(self.raw_data_path, filename)
            
            # Create year-specific data structure
            year_data = {
                'metadata': {
                    **personnel_data['metadata'],
                    'year_filter': year,
                    'events_with_personnel_in_year': len(year_records),
                    'total_personnel_in_year': sum(record['personnel_count'] for record in year_records),
                    'file_created': datetime.now().isoformat(),
                    'data_type': 'personnel_by_event'
                },
                'personnel_records': year_records  # This contains event-personnel data
            }
            
            save_json(year_data, file_path)
            saved_files.append(file_path)
            total_personnel = sum(record['personnel_count'] for record in year_records)
            self.logger.info(f"Personnel for year {year} saved to: {file_path} ({len(year_records)} events, {total_personnel} personnel)")
        
        # Create a summary index file
        index_filename = f"raw_personnel_by_event_index_{timestamp}.json"
        index_file_path = os.path.join(self.raw_data_path, index_filename)
        
        index_data = {
            'metadata': {
                **personnel_data['metadata'],
                'split_by_year': True,
                'data_type': 'personnel_by_event',
                'total_files': len(saved_files),
                'years_covered': list(personnel_by_year.keys()),
                'index_created': datetime.now().isoformat()
            },
            'files': [
                {
                    'year': year,
                    'file_path': os.path.basename(file_path),
                    'events_count': len(year_records),
                    'personnel_count': sum(record['personnel_count'] for record in year_records),
                    'data_type': 'personnel_by_event'
                }
                for year, year_records, file_path in 
                [(year, personnel_by_year[year], file_path) for year, file_path in 
                 zip(personnel_by_year.keys(), saved_files)]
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
        temp_files = glob.glob(os.path.join(self.raw_data_path, "temp_personnel_progress_*.json"))
        for temp_file in temp_files:
            try:
                os.remove(temp_file)
                self.logger.info(f"Cleaned up temporary file: {temp_file}")
            except Exception as e:
                self.logger.warning(f"Could not remove temporary file {temp_file}: {str(e)}")
    
    def run_collection(self) -> List[str]:
        """
        Run the complete personnel collection process.
        
        Returns:
            List of paths to saved files
        """
        self.logger.info("Starting IFRC Personnel Collection Process")
        
        try:
            # Collect personnel data organized by year
            personnel_data = self.collect_personnel_by_events()
            
            # Save data split by year
            saved_files = self.save_personnel_by_year(personnel_data)
            
            self.logger.info(f"Personnel collection process completed successfully")
            self.logger.info(f"Files created: {len(saved_files)}")
            for file_path in saved_files:
                self.logger.info(f"  - {os.path.basename(file_path)}")
            
            return saved_files
            
        except Exception as e:
            self.logger.error(f"Error in personnel collection process: {str(e)}")
            raise


def main():
    """Main function to run personnel collection."""
    collector = PersonnelCollector()
    saved_files = collector.run_collection()
    
    print("\nPersonnel Collection Completed!")
    print(f"Created {len(saved_files)} files:")
    for file_path in saved_files:
        print(f"  - {os.path.basename(file_path)}")


if __name__ == "__main__":
    main()