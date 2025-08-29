import os
import yaml
import time
from datetime import datetime
from typing import Dict, Any, List

from common.api_client import IFRCAPIClient
from common.utils import save_json, setup_logging, ensure_directory


class DisasterTypeCollector:
    """Collector for IFRC disaster type data."""
    
    def __init__(self, config_path: str = None):
        if config_path is None:
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            config_path = os.path.join(project_root, "config.yaml")
        
        with open(config_path, 'r', encoding='utf-8') as file:
            self.config = yaml.safe_load(file)
        
        self.api_client = IFRCAPIClient(config_path)
        self.logger = setup_logging('data_collection')
        
        # Configuration from YAML
        self.batch_size = self.config['data_collection']['batch_size']
        
        # Get project root directory and construct absolute paths
        self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_data'], 'disaster_types')
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
    
    def collect_disaster_types(self) -> Dict[str, Any]:
        """
        Collect disaster types from IFRC API.
        
        Returns:
            Dictionary containing collected disaster types data
        """
        self.logger.info("Starting disaster types collection")
        
        all_disaster_types = []
        offset = 0
        total_collected = 0
        
        while True:
            # Prepare API parameters
            params = {
                'limit': self.batch_size,
                'offset': offset,
                'format': 'json'
            }
            
            try:
                self.logger.info(f"Fetching disaster types batch: offset={offset}, limit={self.batch_size}")
                response = self.api_client.make_request(self.api_client.endpoints['disaster_type'], params=params)
                
                # Extract disaster types from response
                disaster_types = response.get('results', [])
                
                if not disaster_types:
                    self.logger.info("No more disaster types to fetch")
                    break
                
                all_disaster_types.extend(disaster_types)
                total_collected += len(disaster_types)
                
                self.logger.info(f"Collected {len(disaster_types)} disaster types in this batch. Total: {total_collected}")
                
                # Show sample of collected data
                if offset == 0 and disaster_types:
                    sample_type = disaster_types[0]
                    self.logger.info(f"Sample disaster type structure: {list(sample_type.keys())}")
                    type_id = sample_type.get('id', 'N/A')
                    type_name = sample_type.get('name', 'Unknown')
                    self.logger.info(f"Sample disaster type: ID={type_id}, Name={type_name}")
                
                # Show overall progress
                if response.get('count'):
                    progress = (offset + len(disaster_types)) / response.get('count') * 100
                    self.logger.info(f"Progress: {progress:.1f}% ({offset + len(disaster_types)}/{response.get('count')})")
                
                # Check if there are more pages
                if not response.get('next'):
                    self.logger.info("Reached last page")
                    break
                
                offset += self.batch_size
                
            except Exception as e:
                self.logger.error(f"Error fetching disaster types at offset {offset}: {str(e)}")
                break
        
        # Prepare final data structure
        disaster_types_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'disaster_types',
                'total_disaster_types': len(all_disaster_types),
                'api_endpoint': self.api_client.base_url + self.api_client.endpoints['disaster_type'],
                'data_source': 'disaster_type_api'
            },
            'disaster_types': all_disaster_types
        }
        
        self.logger.info(f"Disaster types collection completed. Total disaster types collected: {len(all_disaster_types)}")
        
        # Show summary statistics
        if all_disaster_types:
            # Analyze disaster type data structure
            disaster_type_fields = set()
            for disaster_type in all_disaster_types:
                disaster_type_fields.update(disaster_type.keys())
            
            self.logger.info(f"Disaster type data fields: {sorted(disaster_type_fields)}")
            
            # Show some sample disaster types
            sample_types = [
                f"ID {dt.get('id')}: {dt.get('name', 'Unknown')}" 
                for dt in all_disaster_types[:10]
            ]
            self.logger.info(f"Sample disaster types: {sample_types}")
        
        return disaster_types_data
    
    def save_disaster_types(self, disaster_types_data: Dict[str, Any]) -> str:
        """
        Save disaster types data to JSON file.
        
        Args:
            disaster_types_data: Disaster types data to save
            
        Returns:
            Path to saved file
        """
        # Generate filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"raw_disaster_types_{timestamp}.json"
        file_path = os.path.join(self.raw_data_path, filename)
        
        save_json(disaster_types_data, file_path)
        self.logger.info(f"Disaster types data saved to: {file_path}")
        
        return file_path
    
    def run_collection(self) -> str:
        """
        Run the complete disaster types collection process.
        
        Returns:
            Path to saved file
        """
        self.logger.info("Starting IFRC disaster types data collection process")
        
        try:
            # Collect disaster types
            disaster_types_data = self.collect_disaster_types()
            
            # Save to file
            file_path = self.save_disaster_types(disaster_types_data)
            
            self.logger.info(f"Disaster types collection process completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in disaster types collection process: {str(e)}")
            raise


def main():
    """Main function to run disaster types collection."""
    collector = DisasterTypeCollector()
    file_path = collector.run_collection()
    print(f"\nDisaster Types Collection Completed!")
    print(f"Disaster types data saved to: {file_path}")


if __name__ == "__main__":
    main()