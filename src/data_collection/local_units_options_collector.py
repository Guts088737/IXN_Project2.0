import os
import yaml
import time
from datetime import datetime
from typing import Dict, Any, List

from common.api_client import IFRCAPIClient
from common.utils import save_json, setup_logging, ensure_directory


class LocalUnitsOptionsCollector:
    """Collector for IFRC local units options data."""
    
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
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_data'], 'local_units_options')
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
    
    def collect_local_units_options(self) -> Dict[str, Any]:
        """
        Collect local units options from IFRC API.
        This API returns option categories directly, not in paginated format.
        
        Returns:
            Dictionary containing collected local units options data
        """
        self.logger.info("Starting local units options collection")
        
        try:
            self.logger.info("Fetching local units options data")
            response = self.api_client.make_request(
                self.api_client.endpoints['local_units_options'], 
                params={'format': 'json'}
            )
            
            # This API returns option categories directly
            if not response:
                self.logger.warning("No local units options data received")
                return {
                    'metadata': {
                        'collection_date': datetime.now().isoformat(),
                        'collection_type': 'local_units_options',
                        'total_categories': 0,
                        'api_endpoint': self.api_client.base_url + self.api_client.endpoints['local_units_options'],
                        'data_source': 'local_units_options_api'
                    },
                    'local_units_options': {}
                }
            
            self.logger.info(f"Received local units options with categories: {list(response.keys())}")
            
            # Count total options across all categories
            total_options = 0
            for category, options in response.items():
                if isinstance(options, list):
                    total_options += len(options)
                    self.logger.info(f"Category '{category}': {len(options)} options")
            
            # Show sample data
            if 'type' in response and response['type']:
                sample_type = response['type'][0]
                self.logger.info(f"Sample type option: {sample_type}")
            
            # Prepare final data structure
            options_data = {
                'metadata': {
                    'collection_date': datetime.now().isoformat(),
                    'collection_type': 'local_units_options',
                    'total_categories': len(response.keys()),
                    'total_options': total_options,
                    'categories': list(response.keys()),
                    'api_endpoint': self.api_client.base_url + self.api_client.endpoints['local_units_options'],
                    'data_source': 'local_units_options_api'
                },
                'local_units_options': response
            }
            
            self.logger.info(f"Local units options collection completed")
            self.logger.info(f"Total categories: {len(response.keys())}")
            self.logger.info(f"Total options across all categories: {total_options}")
            
            return options_data
            
        except Exception as e:
            self.logger.error(f"Error fetching local units options: {str(e)}")
            raise
    
    def save_local_units_options(self, options_data: Dict[str, Any]) -> str:
        """
        Save local units options data to JSON file.
        
        Args:
            options_data: Options data to save
            
        Returns:
            Path to saved file
        """
        # Generate filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"raw_local_units_options_{timestamp}.json"
        file_path = os.path.join(self.raw_data_path, filename)
        
        save_json(options_data, file_path)
        self.logger.info(f"Local units options data saved to: {file_path}")
        
        return file_path
    
    def run_collection(self) -> str:
        """
        Run the complete local units options collection process.
        
        Returns:
            Path to saved file
        """
        self.logger.info("Starting IFRC local units options data collection process")
        
        try:
            # Collect local units options
            options_data = self.collect_local_units_options()
            
            # Save to file
            file_path = self.save_local_units_options(options_data)
            
            self.logger.info(f"Local units options collection process completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in local units options collection process: {str(e)}")
            raise


def main():
    """Main function to run local units options collection."""
    collector = LocalUnitsOptionsCollector()
    file_path = collector.run_collection()
    print(f"\nLocal Units Options Collection Completed!")
    print(f"Local units options data saved to: {file_path}")


if __name__ == "__main__":
    main()