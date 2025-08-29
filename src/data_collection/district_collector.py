import os
import yaml
import time
from datetime import datetime
from typing import Dict, Any, List

from common.api_client import IFRCAPIClient
from common.utils import save_json, setup_logging, ensure_directory


class DistrictCollector:
    """Collector for IFRC district data."""
    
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
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_districts'])
        self.raw_districts_filename = self.config['file_names']['raw_districts']
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
    
    def collect_districts(self) -> Dict[str, Any]:
        """
        Collect districts from IFRC API.
        
        Returns:
            Dictionary containing collected districts data
        """
        self.logger.info("Starting district collection")
        
        all_districts = []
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
                self.logger.info(f"Fetching districts batch: offset={offset}, limit={self.batch_size}")
                response = self.api_client.make_request('/district/', params=params)
                
                # Extract districts from response
                districts = response.get('results', [])
                
                if not districts:
                    self.logger.info("No more districts to fetch")
                    break
                
                all_districts.extend(districts)
                total_collected += len(districts)
                
                self.logger.info(f"Collected {len(districts)} districts in this batch. Total: {total_collected}")
                
                # Show sample of collected data
                if offset == 0 and districts:
                    sample_district = districts[0]
                    self.logger.info(f"Sample district structure: {list(sample_district.keys())}")
                    self.logger.info(f"Sample district: ID={sample_district.get('id')}, Name={sample_district.get('name')}")
                
                # Show overall progress
                if response.get('count'):
                    progress = (offset + len(districts)) / response.get('count') * 100
                    self.logger.info(f"Progress: {progress:.1f}% ({offset + len(districts)}/{response.get('count')})")
                
                # Check if there are more pages
                if not response.get('next'):
                    self.logger.info("Reached last page")
                    break
                
                offset += self.batch_size
                
            except Exception as e:
                self.logger.error(f"Error fetching districts at offset {offset}: {str(e)}")
                break
        
        # Prepare final data structure
        districts_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'districts',
                'total_districts': len(all_districts),
                'api_endpoint': self.api_client.base_url + '/district/',
                'data_source': 'district_api'
            },
            'districts': all_districts
        }
        
        self.logger.info(f"District collection completed. Total districts collected: {len(all_districts)}")
        
        # Show summary statistics
        if all_districts:
            # Analyze district data structure
            district_fields = set()
            for district in all_districts:
                district_fields.update(district.keys())
            
            self.logger.info(f"District data fields: {sorted(district_fields)}")
            
            # Show some sample districts
            sample_districts = [
                f"ID {d.get('id')}: {d.get('name', 'Unknown')}" 
                for d in all_districts[:5]
            ]
            self.logger.info(f"Sample districts: {sample_districts}")
            
            # Analyze country distribution if available
            if 'country' in district_fields:
                country_counts = {}
                for district in all_districts:
                    country = district.get('country')
                    if country:
                        if isinstance(country, dict):
                            country_name = country.get('name', 'Unknown')
                        else:
                            country_name = str(country)
                        country_counts[country_name] = country_counts.get(country_name, 0) + 1
                
                top_countries = sorted(country_counts.items(), key=lambda x: x[1], reverse=True)[:10]
                self.logger.info(f"Top countries by district count: {top_countries}")
        
        return districts_data
    
    def save_districts(self, districts_data: Dict[str, Any]) -> str:
        """
        Save districts data to JSON file.
        
        Args:
            districts_data: Districts data to save
            
        Returns:
            Path to saved file
        """
        # Generate filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{self.raw_districts_filename}_{timestamp}.json"
        file_path = os.path.join(self.raw_data_path, filename)
        
        save_json(districts_data, file_path)
        self.logger.info(f"Districts data saved to: {file_path}")
        
        return file_path
    
    def run_collection(self) -> str:
        """
        Run the complete district collection process.
        
        Returns:
            Path to saved file
        """
        self.logger.info("Starting IFRC district data collection process")
        
        try:
            # Collect districts
            districts_data = self.collect_districts()
            
            # Save to file
            file_path = self.save_districts(districts_data)
            
            self.logger.info(f"District collection process completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in district collection process: {str(e)}")
            raise


def main():
    """Main function to run district collection."""
    collector = DistrictCollector()
    file_path = collector.run_collection()
    print(f"\nDistrict Collection Completed!")
    print(f"Districts data saved to: {file_path}")


if __name__ == "__main__":
    main()