import sys
import os
import yaml
from datetime import datetime, timedelta
from typing import Dict, Any, List
from collections import defaultdict

from common.api_client import IFRCAPIClient
from common.utils import save_json, get_date_range, setup_logging, ensure_directory


class EventCollector:
    """Collector for IFRC event data."""
    
    def __init__(self, config_path: str = None):
        if config_path is None:
            # Get project root directory (two levels up from current file)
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
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_events'])
        self.raw_events_filename = self.config['file_names']['raw_events']
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
    
    def collect_events(self) -> Dict[str, Any]:
        """
        Collect events from IFRC API for the last N years, organized by year.
        
        Returns:
            Dictionary containing collected events data organized by year
        """
        self.logger.info(f"Starting event collection for last {self.historical_years} years")
        
        # Get date range for filtering
        start_date, end_date = get_date_range(self.historical_years)
        self.logger.info(f"Collecting events from {start_date} to {end_date}")
        
        # Group events by year as we collect them
        events_by_year = defaultdict(list)
        offset = 0
        total_collected = 0
        
        while True:
            # Prepare API parameters
            params = {
                'limit': self.batch_size,
                'offset': offset,
                'disaster_start_date__gte': start_date,
                'disaster_start_date__lte': end_date,
                'format': 'json'
            }
            
            try:
                self.logger.info(f"Fetching events batch: offset={offset}, limit={self.batch_size}")
                response = self.api_client.get_events(params)
                
                # Extract events from response
                events = response.get('results', [])
                
                if not events:
                    self.logger.info("No more events to fetch")
                    break
                
                # Group events by year
                for event in events:
                    # Determine year from disaster_start_date
                    year = self._extract_year_from_event(event)
                    events_by_year[year].append(event)
                
                total_collected += len(events)
                
                self.logger.info(f"Collected {len(events)} events in this batch. Total: {total_collected}")
                
                # Show current year distribution
                if events_by_year:
                    year_stats = {year: len(events) for year, events in events_by_year.items()}
                    self.logger.info(f"Current year distribution: {year_stats}")
                
                # Check if there are more pages
                if not response.get('next'):
                    self.logger.info("Reached last page")
                    break
                
                offset += self.batch_size
                
            except Exception as e:
                self.logger.error(f"Error fetching events at offset {offset}: {str(e)}")
                break
        
        # Prepare final data structure
        events_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'events_by_year',
                'historical_years': self.historical_years,
                'date_range': {
                    'start': start_date,
                    'end': end_date
                },
                'total_events': total_collected,
                'years_covered': list(events_by_year.keys()),
                'api_endpoint': self.api_client.base_url + self.api_client.endpoints['events']
            },
            'events_by_year': dict(events_by_year)  # Convert defaultdict to regular dict
        }
        
        self.logger.info(f"Event collection completed. Total events collected: {total_collected}")
        self.logger.info(f"Years covered: {list(events_by_year.keys())}")
        for year, events in events_by_year.items():
            self.logger.info(f"  {year}: {len(events)} events")
        
        return events_data
    
    def _extract_year_from_event(self, event_data: Dict[str, Any]) -> str:
        """
        Extract year from event data by checking various date fields.
        
        Args:
            event_data: Event data dictionary
            
        Returns:
            Year as string, 'unknown' if no valid date found
        """
        # List of possible date fields to check (in order of preference)
        date_fields = [
            'disaster_start_date',
            'created_at',
            'updated_at'
        ]
        
        for field in date_fields:
            date_value = event_data.get(field)
            if date_value and isinstance(date_value, str):
                try:
                    # Extract year from date string (assuming YYYY-MM-DD format)
                    year = date_value.split('-')[0]
                    if year.isdigit() and len(year) == 4:
                        return year
                except:
                    continue
        
        # If no valid date found, return unknown
        return 'unknown'
    
    def save_events_by_year(self, events_data: Dict[str, Any]) -> List[str]:
        """
        Save events data to separate JSON files by year.
        
        Args:
            events_data: Events data organized by year
            
        Returns:
            List of paths to saved files
        """
        events_by_year = events_data.get('events_by_year', {})
        saved_files = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Save each year's data to separate files
        for year, year_events in events_by_year.items():
            filename = f"{self.raw_events_filename}_{year}_{timestamp}.json"
            file_path = os.path.join(self.raw_data_path, filename)
            
            # Create year-specific data structure
            year_data = {
                'metadata': {
                    **events_data['metadata'],
                    'year_filter': year,
                    'events_in_year': len(year_events),
                    'file_created': datetime.now().isoformat(),
                    'data_type': 'events_by_year'
                },
                'events': year_events
            }
            
            save_json(year_data, file_path)
            saved_files.append(file_path)
            self.logger.info(f"Events for year {year} saved to: {file_path} ({len(year_events)} events)")
        
        # Create a summary index file
        index_filename = f"{self.raw_events_filename}_index_{timestamp}.json"
        index_file_path = os.path.join(self.raw_data_path, index_filename)
        
        index_data = {
            'metadata': {
                **events_data['metadata'],
                'split_by_year': True,
                'data_type': 'events_index',
                'total_files': len(saved_files),
                'years_covered': list(events_by_year.keys()),
                'index_created': datetime.now().isoformat()
            },
            'files': [
                {
                    'year': year,
                    'file_path': os.path.basename(file_path),
                    'event_count': len(year_events),
                    'data_type': 'events_by_year'
                }
                for year, year_events, file_path in 
                [(year, events_by_year[year], file_path) for year, file_path in 
                 zip(events_by_year.keys(), saved_files)]
            ]
        }
        
        save_json(index_data, index_file_path)
        saved_files.append(index_file_path)
        self.logger.info(f"Index file created: {index_file_path}")
        
        return saved_files
    
    def run_collection(self) -> List[str]:
        """
        Run the complete event collection process.
        
        Returns:
            List of paths to saved files
        """
        self.logger.info("Starting IFRC event data collection process")
        
        try:
            # Collect events organized by year
            events_data = self.collect_events()
            
            # Save data split by year
            saved_files = self.save_events_by_year(events_data)
            
            self.logger.info(f"Event collection process completed successfully")
            self.logger.info(f"Files created: {len(saved_files)}")
            for file_path in saved_files:
                self.logger.info(f"  - {os.path.basename(file_path)}")
            
            return saved_files
            
        except Exception as e:
            self.logger.error(f"Error in event collection process: {str(e)}")
            raise


def main():
    """Main function to run event collection."""
    collector = EventCollector()
    saved_files = collector.run_collection()
    
    print("\nEvent Collection Completed!")
    print(f"Created {len(saved_files)} files:")
    for file_path in saved_files:
        print(f"  - {os.path.basename(file_path)}")


if __name__ == "__main__":
    main()