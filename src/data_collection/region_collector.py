import os
import yaml
import time
from datetime import datetime
from typing import Dict, Any, List

from common.api_client import IFRCAPIClient
from common.utils import save_json, setup_logging, ensure_directory


class RegionCollector:
    """Collector for IFRC region data."""
    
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
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_regions'])
        self.raw_regions_filename = self.config['file_names']['raw_regions']
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
    
    def collect_regions(self) -> Dict[str, Any]:
        """
        Collect regions from IFRC API.
        
        Returns:
            Dictionary containing collected regions data
        """
        self.logger.info("Starting region collection")
        
        all_regions = []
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
                self.logger.info(f"Fetching regions batch: offset={offset}, limit={self.batch_size}")
                response = self.api_client.make_request('/region/', params=params)
                
                # Extract regions from response
                regions = response.get('results', [])
                
                if not regions:
                    self.logger.info("No more regions to fetch")
                    break
                
                all_regions.extend(regions)
                total_collected += len(regions)
                
                self.logger.info(f"Collected {len(regions)} regions in this batch. Total: {total_collected}")
                
                # Show sample of collected data
                if offset == 0 and regions:
                    sample_region = regions[0]
                    self.logger.info(f"Sample region structure: {list(sample_region.keys())}")
                    self.logger.info(f"Sample region: ID={sample_region.get('id')}, Name={sample_region.get('name')}")
                
                # Check if there are more pages
                if not response.get('next'):
                    self.logger.info("Reached last page")
                    break
                
                offset += self.batch_size
                
            except Exception as e:
                self.logger.error(f"Error fetching regions at offset {offset}: {str(e)}")
                break
        
        # Prepare final data structure
        regions_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'regions',
                'total_regions': len(all_regions),
                'api_endpoint': self.api_client.base_url + '/region/',
                'data_source': 'region_api'
            },
            'regions': all_regions
        }
        
        self.logger.info(f"Region collection completed. Total regions collected: {len(all_regions)}")
        
        # Show summary statistics
        if all_regions:
            # Analyze region data structure
            region_fields = set()
            for region in all_regions:
                region_fields.update(region.keys())
            
            self.logger.info(f"Region data fields: {sorted(region_fields)}")
            
            # Show some sample regions
            sample_regions = [
                f"ID {r.get('id')}: {r.get('name', 'Unknown')}" 
                for r in all_regions[:5]
            ]
            self.logger.info(f"Sample regions: {sample_regions}")
        
        return regions_data
    
    def save_regions(self, regions_data: Dict[str, Any]) -> str:
        """
        Save regions data to JSON file.
        
        Args:
            regions_data: Regions data to save
            
        Returns:
            Path to saved file
        """
        # Generate filename with timestamp
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"{self.raw_regions_filename}_{timestamp}.json"
        file_path = os.path.join(self.raw_data_path, filename)
        
        save_json(regions_data, file_path)
        self.logger.info(f"Regions data saved to: {file_path}")
        
        return file_path
    
    def run_collection(self) -> str:
        """
        Run the complete region collection process.
        
        Returns:
            Path to saved file
        """
        self.logger.info("Starting IFRC region data collection process")
        
        try:
            # Collect regions
            regions_data = self.collect_regions()
            
            # Save to file
            file_path = self.save_regions(regions_data)
            
            self.logger.info(f"Region collection process completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in region collection process: {str(e)}")
            raise


def main():
    """Main function to run region collection."""
    collector = RegionCollector()
    file_path = collector.run_collection()
    print(f"\nRegion Collection Completed!")
    print(f"Regions data saved to: {file_path}")


if __name__ == "__main__":
    main()