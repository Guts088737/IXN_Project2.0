import os
import yaml
import glob
import time
from datetime import datetime
from typing import Dict, Any, List, Set, Optional
from collections import defaultdict

from common.api_client import IFRCAPIClient
from common.utils import save_json, get_date_range, setup_logging, ensure_directory, load_json


class ERUCollector:
    """Collector for IFRC ERU (Emergency Response Units) data based on event IDs."""
    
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
        
        # Create ERU specific path
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_data'], 'eru')
        self.raw_events_path = os.path.join(self.project_root, self.config['paths']['raw_events'])
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
        
        # Cache for valid event IDs
        self.valid_event_ids = set()
    
    def load_existing_event_ids(self) -> Set[int]:
        """
        Load event IDs from previously collected event data.
        
        Returns:
            Set of valid event IDs
        """
        self.logger.info("Loading existing event IDs from collected data")
        
        event_ids = set()
        
        # Find all event data files in the events directory (excluding index files)
        event_files = glob.glob(os.path.join(self.raw_events_path, "raw_events_2*.json"))
        
        if not event_files:
            self.logger.error("No existing event data files found. Please run event collection first.")
            return event_ids
        
        self.logger.info(f"Found {len(event_files)} event data files to process")
        
        # Load all event files to get complete event IDs
        total_events_processed = 0
        for event_file in event_files:
            self.logger.info(f"Processing event file: {os.path.basename(event_file)}")
            
            try:
                event_data = load_json(event_file)
                events = event_data.get('events', [])
                total_events_processed += len(events)
                file_event_ids = 0
                
                for event in events:
                    event_id = event.get('id')
                    if event_id:
                        event_ids.add(event_id)
                        file_event_ids += 1
                
                self.logger.info(f"File {os.path.basename(event_file)}: {len(events)} events, {file_event_ids} event IDs found")
                
            except Exception as e:
                self.logger.error(f"Error loading event file {event_file}: {str(e)}")
                continue
        
        self.logger.info(f"=== Event ID Loading Complete ===")
        self.logger.info(f"Total events processed: {total_events_processed}")
        self.logger.info(f"Total unique event IDs found: {len(event_ids)}")
        
        return event_ids
    
    def collect_eru_details(self) -> Dict[str, Any]:
        """
        Collect ERU data from IFRC API, filtered by existing event IDs and organized by year.
        
        Returns:
            Dictionary containing collected ERU data organized by year
        """
        self.logger.info("=== Starting ERU Data Collection ===")
        
        # Load valid event IDs
        self.valid_event_ids = self.load_existing_event_ids()
        
        if not self.valid_event_ids:
            self.logger.error("No valid event IDs found. Cannot proceed with ERU collection.")
            return {'metadata': {}, 'eru_by_year': {}}
        
        self.logger.info(f"Starting ERU collection for {len(self.valid_event_ids)} event IDs")
        
        # Group ERU data by year as we collect them
        eru_by_year = defaultdict(list)
        offset = 0
        total_processed = 0
        total_matched = 0
        total_detailed_collected = 0
        consecutive_empty_batches = 0
        max_empty_batches = 5
        
        # Statistics for analysis
        eru_stats = {
            'total_eru_records': 0,
            'eru_with_event_field': 0,
            'eru_with_deployed_to': 0,
            'eru_with_valid_event_id': 0
        }
        
        # Progress tracking for saving intermediate results
        last_save_time = time.time()
        save_interval = 300  # Save every 5 minutes
        
        while True:
            # Prepare API parameters for ERU list
            params = {
                'limit': self.batch_size,
                'offset': offset,
                'format': 'json'
            }
            
            try:
                start_time = time.time()
                self.logger.info(f"Fetching ERU batch: offset={offset}, limit={self.batch_size}")
                
                response = self.api_client.make_request('/eru/', params=params)
                
                request_time = time.time() - start_time
                self.logger.info(f"API response received in {request_time:.2f} seconds")
                
                # Extract ERU data from response
                eru_list = response.get('results', [])
                
                if not eru_list:
                    self.logger.info("No more ERU data to fetch")
                    break
                
                # Filter ERU data by valid event IDs and collect details
                batch_matches = 0
                batch_detailed = 0
                
                for eru in eru_list:
                    eru_stats['total_eru_records'] += 1
                    
                    # Check if ERU is associated with a valid event
                    event_id = eru.get('event')
                    deployed_to_event_id = None
                    
                    # Statistics collection
                    if event_id is not None:
                        eru_stats['eru_with_event_field'] += 1
                    
                    # Handle different event field formats
                    if isinstance(event_id, dict):
                        event_id = event_id.get('id')
                    elif isinstance(event_id, int):
                        # event_id is already the ID
                        pass
                    
                    # Also check deployed_to field for event association
                    deployed_to = eru.get('deployed_to')
                    if deployed_to is not None:
                        eru_stats['eru_with_deployed_to'] += 1
                        if isinstance(deployed_to, dict):
                            deployed_to_event_id = deployed_to.get('id')
                    
                    # Use either direct event ID or deployed_to event ID
                    final_event_id = event_id or deployed_to_event_id
                    
                    if final_event_id and final_event_id in self.valid_event_ids:
                        eru_stats['eru_with_valid_event_id'] += 1
                        batch_matches += 1
                        total_matched += 1
                        
                        # Get detailed ERU data
                        eru_detail = self.get_eru_details(eru.get('id'))
                        
                        if eru_detail:
                            batch_detailed += 1
                            total_detailed_collected += 1
                            
                            # Determine year for grouping - try multiple date fields
                            year = self._extract_year_from_eru(eru_detail)
                            
                            # Add detailed data to year group
                            eru_by_year[year].append(eru_detail)
                            
                            self.logger.debug(f"Collected detailed ERU {eru.get('id')} for year {year}")
                        else:
                            self.logger.warning(f"Failed to collect details for ERU ID: {eru.get('id')}")
                
                # Track consecutive empty batches for early exit
                if batch_matches == 0:
                    consecutive_empty_batches += 1
                    self.logger.info(f"No matches in batch (consecutive empty: {consecutive_empty_batches}/{max_empty_batches})")
                else:
                    consecutive_empty_batches = 0
                
                total_processed += len(eru_list)
                
                self.logger.info(f"Batch: processed {len(eru_list)}, matched {batch_matches}, detailed {batch_detailed}. "
                               f"Total: processed {total_processed}, matched {total_matched}, detailed {total_detailed_collected}")
                
                # Show progress and year distribution
                if eru_by_year:
                    year_stats = {year: len(erus) for year, erus in eru_by_year.items()}
                    self.logger.info(f"Current year distribution: {year_stats}")
                
                # Show overall progress
                if response.get('count'):
                    progress = (offset + len(eru_list)) / response.get('count') * 100
                    self.logger.info(f"Progress: {progress:.1f}% ({offset + len(eru_list)}/{response.get('count')})")
                
                # Save intermediate results every 5 minutes
                current_time = time.time()
                if current_time - last_save_time > save_interval:
                    self.save_intermediate_results(eru_by_year)
                    last_save_time = current_time
                
                # Early exit if too many consecutive empty batches
                if consecutive_empty_batches >= max_empty_batches:
                    self.logger.info(f"Stopping early: {max_empty_batches} consecutive batches with no matches")
                    self.logger.info("This likely means we've moved beyond relevant data")
                    break
                
                # Check if there are more pages
                if not response.get('next'):
                    self.logger.info("Reached last page")
                    break
                
                offset += self.batch_size
                
            except Exception as e:
                self.logger.error(f"Error fetching ERU data at offset {offset}: {str(e)}")
                self.logger.info("Continuing with next batch...")
                offset += self.batch_size
                continue
        
        # Prepare final data structure
        eru_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'eru_by_year',
                'historical_years': self.historical_years,
                'total_eru_processed': total_processed,
                'total_eru_matched': total_matched,
                'total_eru_detailed': total_detailed_collected,
                'valid_event_ids_count': len(self.valid_event_ids),
                'success_rate': (total_detailed_collected / total_matched * 100) if total_matched > 0 else 0,
                'years_covered': list(eru_by_year.keys()),
                'api_endpoint_list': self.api_client.base_url + '/eru/',
                'api_endpoint_detail': self.api_client.base_url + '/eru/{id}/',
                'data_source': 'eru_list_and_detail_apis'
            },
            'eru_by_year': dict(eru_by_year)  # Convert defaultdict to regular dict
        }
        
        self.logger.info(f"=== ERU Data Collection Complete ===")
        self.logger.info(f"ERU数据统计:")
        self.logger.info(f"  总ERU记录数: {eru_stats['total_eru_records']}")
        self.logger.info(f"  有event字段的ERU: {eru_stats['eru_with_event_field']}")
        self.logger.info(f"  有deployed_to字段的ERU: {eru_stats['eru_with_deployed_to']}")
        self.logger.info(f"  与我们事件ID匹配的ERU: {eru_stats['eru_with_valid_event_id']}")
        self.logger.info(f"Total ERU processed: {total_processed}")
        self.logger.info(f"Total ERU matched by event ID: {total_matched}")
        self.logger.info(f"Total ERU detailed collected: {total_detailed_collected}")
        self.logger.info(f"Success rate: {eru_data['metadata']['success_rate']:.1f}%")
        self.logger.info(f"Years covered: {list(eru_by_year.keys())}")
        for year, erus in eru_by_year.items():
            self.logger.info(f"  {year}: {len(erus)} ERU records")
        
        return eru_data
    
    def _extract_year_from_eru(self, eru_data: Dict[str, Any]) -> str:
        """
        Extract year from ERU data by checking various date fields.
        
        Args:
            eru_data: ERU data dictionary
            
        Returns:
            Year as string, 'unknown' if no valid date found
        """
        # List of possible date fields to check (in order of preference)
        date_fields = [
            'deployed_to',  # Check deployed_to date fields if it's an object
            'created_at',
            'updated_at'
        ]
        
        # First check if deployed_to has date information
        deployed_to = eru_data.get('deployed_to')
        if deployed_to and isinstance(deployed_to, dict):
            # Check various date fields in deployed_to
            deployed_date_fields = ['disaster_start_date', 'created_at', 'updated_at']
            for field in deployed_date_fields:
                date_value = deployed_to.get(field)
                if date_value and isinstance(date_value, str):
                    try:
                        year = date_value.split('-')[0]
                        if year.isdigit() and len(year) == 4:
                            return year
                    except:
                        continue
        
        # Then check direct fields in ERU data
        for field in date_fields:
            if field == 'deployed_to':
                continue  # Already checked above
            date_value = eru_data.get(field)
            if date_value and isinstance(date_value, str):
                try:
                    year = date_value.split('-')[0]
                    if year.isdigit() and len(year) == 4:
                        return year
                except:
                    continue
        
        # If no valid date found, return unknown
        return 'unknown'
    
    def save_intermediate_results(self, eru_by_year: defaultdict):
        """Save intermediate results during collection for crash recovery."""
        self.logger.info("Saving intermediate ERU results...")
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        temp_filename = f"temp_eru_progress_{timestamp}.json"
        temp_file_path = os.path.join(self.raw_data_path, temp_filename)
        
        temp_data = {
            'metadata': {
                'save_type': 'intermediate',
                'save_time': datetime.now().isoformat(),
                'years_covered': list(eru_by_year.keys()),
                'total_eru': sum(len(erus) for erus in eru_by_year.values())
            },
            'eru_by_year': dict(eru_by_year)
        }
        
        save_json(temp_data, temp_file_path)
        self.logger.info(f"Intermediate results saved to: {temp_file_path}")
    
    def get_eru_details(self, eru_id: int) -> Optional[Dict[str, Any]]:
        """
        Get detailed ERU data using the ERU detail API.
        
        Args:
            eru_id: ID of the ERU
            
        Returns:
            Detailed ERU data or None if failed
        """
        try:
            start_time = time.time()
            
            # Use the ERU detail endpoint
            endpoint = f"/eru/{eru_id}/"
            detailed_eru = self.api_client.make_request(endpoint)
            
            request_time = time.time() - start_time
            self.logger.debug(f"Retrieved ERU data for {eru_id} in {request_time:.2f}s")
            
            return detailed_eru
            
        except Exception as e:
            error_msg = str(e)
            if "401" in error_msg or "Unauthorized" in error_msg:
                self.logger.warning(f"Authentication failed for ERU {eru_id} - possibly invalid token")
            elif "404" in error_msg:
                self.logger.debug(f"ERU {eru_id} not found (404)")
            else:
                self.logger.warning(f"Failed to get details for ERU {eru_id}: {error_msg}")
            return None
    
    def save_eru_by_year(self, eru_data: Dict[str, Any]) -> List[str]:
        """
        Save ERU data to separate JSON files by year.
        
        Args:
            eru_data: ERU data organized by year
            
        Returns:
            List of paths to saved files
        """
        eru_by_year = eru_data.get('eru_by_year', {})
        saved_files = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Save each year's detailed data to separate files
        for year, year_eru in eru_by_year.items():
            filename = f"raw_eru_detailed_{year}_{timestamp}.json"
            file_path = os.path.join(self.raw_data_path, filename)
            
            # Create year-specific data structure with detailed ERU
            year_data = {
                'metadata': {
                    **eru_data['metadata'],
                    'year_filter': year,
                    'eru_in_year': len(year_eru),
                    'file_created': datetime.now().isoformat(),
                    'data_type': 'detailed_eru'
                },
                'eru_records': year_eru  # This contains full detailed data
            }
            
            save_json(year_data, file_path)
            saved_files.append(file_path)
            self.logger.info(f"ERU data for year {year} saved to: {file_path} ({len(year_eru)} records)")
        
        # Create a summary index file
        index_filename = f"raw_eru_detailed_index_{timestamp}.json"
        index_file_path = os.path.join(self.raw_data_path, index_filename)
        
        index_data = {
            'metadata': {
                **eru_data['metadata'],
                'split_by_year': True,
                'data_type': 'detailed_eru',
                'total_files': len(saved_files),
                'years_covered': list(eru_by_year.keys()),
                'index_created': datetime.now().isoformat()
            },
            'files': [
                {
                    'year': year,
                    'file_path': os.path.basename(file_path),
                    'eru_count': len(year_eru),
                    'data_type': 'detailed_eru'
                }
                for year, year_eru, file_path in 
                [(year, eru_by_year[year], file_path) for year, file_path in 
                 zip(eru_by_year.keys(), saved_files)]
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
        temp_files = glob.glob(os.path.join(self.raw_data_path, "temp_eru_progress_*.json"))
        for temp_file in temp_files:
            try:
                os.remove(temp_file)
                self.logger.info(f"Cleaned up temporary file: {temp_file}")
            except Exception as e:
                self.logger.warning(f"Could not remove temporary file {temp_file}: {str(e)}")
    
    def run_collection(self) -> List[str]:
        """
        Run the complete ERU collection process.
        
        Returns:
            List of paths to saved files
        """
        self.logger.info("Starting IFRC ERU Collection Process")
        
        try:
            # Collect ERU data organized by year
            eru_data = self.collect_eru_details()
            
            # Save data split by year
            saved_files = self.save_eru_by_year(eru_data)
            
            self.logger.info(f"ERU collection process completed successfully")
            self.logger.info(f"Files created: {len(saved_files)}")
            for file_path in saved_files:
                self.logger.info(f"  - {os.path.basename(file_path)}")
            
            return saved_files
            
        except Exception as e:
            self.logger.error(f"Error in ERU collection process: {str(e)}")
            raise


def main():
    """Main function to run ERU collection."""
    collector = ERUCollector()
    saved_files = collector.run_collection()
    
    print("\nERU Collection Completed!")
    print(f"Created {len(saved_files)} files:")
    for file_path in saved_files:
        print(f"  - {os.path.basename(file_path)}")


if __name__ == "__main__":
    main()