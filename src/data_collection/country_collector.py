import os
import yaml
import time
from datetime import datetime
from typing import Dict, Any, List

from common.api_client import IFRCAPIClient
from common.utils import save_json, setup_logging, ensure_directory


class CountryCollector:
    """Collector for IFRC country data."""
    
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
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_countries'])
        self.raw_countries_filename = self.config['file_names']['raw_countries']
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
    
    def collect_countries(self) -> Dict[str, Any]:
        """
        Collect countries from IFRC API.
        
        Returns:
            Dictionary containing collected countries data
        """
        self.logger.info("Starting country collection")
        
        all_countries = []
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
                self.logger.info(f"Fetching countries batch: offset={offset}, limit={self.batch_size}")
                response = self.api_client.make_request(self.api_client.endpoints['countries'], params=params)
                
                # Extract countries from response
                countries = response.get('results', [])
                
                if not countries:
                    self.logger.info("No more countries to fetch")
                    break
                
                all_countries.extend(countries)
                total_collected += len(countries)
                
                self.logger.info(f"Collected {len(countries)} countries in this batch. Total: {total_collected}")
                
                # Show sample of collected data
                if offset == 0 and countries:
                    sample_country = countries[0]
                    self.logger.info(f"Sample country structure: {list(sample_country.keys())}")
                    country_id = sample_country.get('id', 'N/A')
                    country_name = sample_country.get('name', 'Unknown')
                    country_region = sample_country.get('region', 'Unknown')
                    self.logger.info(f"Sample country: ID={country_id}, Name={country_name}, Region={country_region}")
                
                # Show overall progress
                if response.get('count'):
                    progress = (offset + len(countries)) / response.get('count') * 100
                    self.logger.info(f"Progress: {progress:.1f}% ({offset + len(countries)}/{response.get('count')})")
                
                # Check if there are more pages
                if not response.get('next'):
                    self.logger.info("Reached last page")
                    break
                
                offset += self.batch_size
                
            except Exception as e:
                self.logger.error(f"Error fetching countries at offset {offset}: {str(e)}")
                break
        
        # Prepare final data structure
        countries_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'countries',
                'total_countries': len(all_countries),
                'api_endpoint': self.api_client.base_url + self.api_client.endpoints['countries'],
                'data_source': 'country_api'
            },
            'countries': all_countries
        }
        
        self.logger.info(f"Country collection completed. Total countries collected: {len(all_countries)}")
        
        # Show summary statistics
        if all_countries:
            # Analyze country data structure
            country_fields = set()
            for country in all_countries:
                country_fields.update(country.keys())
            
            self.logger.info(f"Country data fields: {sorted(country_fields)}")
            
            # Show some sample countries
            sample_countries = [
                f"ID {c.get('id')}: {c.get('name', 'Unknown')}" 
                for c in all_countries[:5]
            ]
            self.logger.info(f"Sample countries: {sample_countries}")
            
            # Analyze region distribution if available
            if any('region' in country for country in all_countries):
                region_counts = {}
                for country in all_countries:
                    region = country.get('region')
                    if region is not None:
                        region_counts[region] = region_counts.get(region, 0) + 1
                
                self.logger.info(f"Region distribution: {dict(sorted(region_counts.items()))}")
        
        return countries_data
    
    def save_countries(self, countries_data: Dict[str, Any]) -> str:
        """
        Save countries data to JSON file.
        
        Args:
            countries_data: Countries data to save
            
        Returns:
            Path to saved file
        """
        # Generate filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{self.raw_countries_filename}_{timestamp}.json"
        file_path = os.path.join(self.raw_data_path, filename)
        
        save_json(countries_data, file_path)
        self.logger.info(f"Countries data saved to: {file_path}")
        
        return file_path
    
    def run_collection(self) -> str:
        """
        Run the complete country collection process.
        
        Returns:
            Path to saved file
        """
        self.logger.info("Starting IFRC country data collection process")
        
        try:
            # Collect countries
            countries_data = self.collect_countries()
            
            # Save to file
            file_path = self.save_countries(countries_data)
            
            self.logger.info(f"Country collection process completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in country collection process: {str(e)}")
            raise


def main():
    """Main function to run country collection."""
    collector = CountryCollector()
    file_path = collector.run_collection()
    print(f"\nCountry Collection Completed!")
    print(f"Countries data saved to: {file_path}")


if __name__ == "__main__":
    main()