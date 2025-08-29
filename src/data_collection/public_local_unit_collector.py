import os
import yaml
import glob
import time
from datetime import datetime
from typing import Dict, Any, List, Optional
from collections import defaultdict
from concurrent.futures import ThreadPoolExecutor, as_completed
import threading

from common.api_client import IFRCAPIClient
from common.utils import save_json, setup_logging, ensure_directory, load_json


class PublicLocalUnitCollector:
    """Collector for IFRC public local units data, split by unit count (1000 units per file)."""
    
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
        
        # Create public local units specific path
        self.raw_data_path = os.path.join(self.project_root, self.config['paths']['raw_data'], 'public_local_units')
        
        # Ensure output directory exists
        ensure_directory(self.raw_data_path)
        
        # Configuration for file splitting
        self.units_per_file = 500  # 500 units per file
        
        # Concurrent processing configuration
        self.max_workers = 15  # Number of concurrent threads
        self.thread_local = threading.local()  # Thread-local storage for API clients
    
    def collect_public_local_units_by_count(self) -> Dict[str, Any]:
        """
        Collect detailed public local units data using two-phase concurrent approach:
        Phase 1: Get all unit IDs from list API
        Phase 2: Get detailed data for each unit using concurrent requests
        
        Returns:
            Dictionary containing collected detailed units data organized by file chunks
        """
        self.logger.info("=== Starting Public Local Units Collection by Count (Concurrent Two-Phase) ===")
        self.logger.info(f"Phase 1: Collecting unit IDs from list API")
        self.logger.info(f"Phase 2: Collecting detailed data concurrently with {self.max_workers} threads")
        self.logger.info(f"Will split data into files of {self.units_per_file} units each")
        
        # Phase 1: Collect all unit IDs
        all_unit_ids = self._collect_all_unit_ids()
        
        if not all_unit_ids:
            self.logger.warning("No unit IDs collected, stopping")
            return {'metadata': {}, 'units_by_chunk': {}}
        
        # Phase 2: Collect detailed data concurrently
        all_detailed_units = self._collect_detailed_data_concurrently(all_unit_ids)
        
        # Split detailed units into chunks
        units_by_chunk = self._split_units_into_chunks(all_detailed_units)
        
        # Prepare final data structure
        units_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'public_local_units_detailed_concurrent',
                'total_units_found': len(all_unit_ids),
                'total_units_collected': len(all_detailed_units),
                'total_units_failed': len(all_unit_ids) - len(all_detailed_units),
                'success_rate': (len(all_detailed_units) / len(all_unit_ids) * 100) if all_unit_ids else 0,
                'units_per_file': self.units_per_file,
                'total_chunks': len(units_by_chunk),
                'chunks_created': list(units_by_chunk.keys()),
                'concurrent_workers': self.max_workers,
                'api_endpoint_list': self.api_client.base_url + self.api_client.endpoints['public_local_units'],
                'api_endpoint_detail': self.api_client.base_url + self.api_client.endpoints['public_local_units'] + '{id}/',
                'data_source': 'public_local_units_detailed_concurrent_api'
            },
            'units_by_chunk': units_by_chunk
        }
        
        self.logger.info(f"=== Public Local Units Collection Complete ===")
        self.logger.info(f"Total units collected: {len(all_detailed_units)}")
        self.logger.info(f"Created {len(units_by_chunk)} chunks ({self.units_per_file} units per chunk)")
        for chunk_key, chunk_units in units_by_chunk.items():
            self.logger.info(f"  {chunk_key}: {len(chunk_units)} units")
        
        return units_data
        
        # Split detailed units into chunks
        units_by_chunk = {}
        num_chunks = (len(all_detailed_units) + self.units_per_file - 1) // self.units_per_file  # Ceiling division
        
        for i in range(num_chunks):
            start_idx = i * self.units_per_file
            end_idx = min((i + 1) * self.units_per_file, len(all_detailed_units))
            chunk_units = all_detailed_units[start_idx:end_idx]
            
            chunk_key = f"chunk_{i+1:02d}"
            units_by_chunk[chunk_key] = chunk_units
        
        # Prepare final data structure
        units_data = {
            'metadata': {
                'collection_date': datetime.now().isoformat(),
                'collection_type': 'public_local_units_detailed_by_count',
                'total_units_found': len(all_unit_ids),
                'total_units_collected': total_collected,
                'total_units_failed': total_failed,
                'success_rate': (total_collected / len(all_unit_ids) * 100) if all_unit_ids else 0,
                'units_per_file': self.units_per_file,
                'total_chunks': num_chunks,
                'chunks_created': list(units_by_chunk.keys()),
                'api_endpoint_list': self.api_client.base_url + self.api_client.endpoints['public_local_units'],
                'api_endpoint_detail': self.api_client.base_url + self.api_client.endpoints['public_local_units'] + '{id}/',
                'data_source': 'public_local_units_detailed_api'
            },
            'units_by_chunk': units_by_chunk
        }
        
        self.logger.info(f"=== Public Local Units Collection Complete ===")
        self.logger.info(f"Total units collected: {total_collected}")
        self.logger.info(f"Created {num_chunks} chunks ({self.units_per_file} units per chunk)")
        for chunk_key, chunk_units in units_by_chunk.items():
            self.logger.info(f"  {chunk_key}: {len(chunk_units)} units")
        
        return units_data
    
    def _collect_all_unit_ids(self) -> List[int]:
        """Phase 1: Collect all unit IDs from list API"""
        self.logger.info("Phase 1 - Starting unit ID collection")
        all_unit_ids = []
        offset = 0
        
        while True:
            params = {
                'limit': self.batch_size,
                'offset': offset,
                'format': 'json'
            }
            
            try:
                self.logger.info(f"Phase 1 - Fetching unit IDs batch: offset={offset}, limit={self.batch_size}")
                response = self.api_client.make_request(self.api_client.endpoints['public_local_units'], params=params)
                
                units = response.get('results', [])
                if not units:
                    self.logger.info("Phase 1 - No more units to fetch")
                    break
                
                # Extract unit IDs
                for unit in units:
                    unit_id = unit.get('id')
                    if unit_id:
                        all_unit_ids.append(unit_id)
                
                self.logger.info(f"Phase 1 - Collected {len(units)} unit IDs in this batch. Total: {len(all_unit_ids)}")
                
                if response.get('count'):
                    progress = (offset + len(units)) / response.get('count') * 100
                    self.logger.info(f"Phase 1 - Progress: {progress:.1f}% ({offset + len(units)}/{response.get('count')})")
                
                if not response.get('next'):
                    break
                
                offset += self.batch_size
                
            except Exception as e:
                self.logger.error(f"Phase 1 - Error fetching unit IDs at offset {offset}: {str(e)}")
                break
        
        self.logger.info(f"Phase 1 Complete - Collected {len(all_unit_ids)} unit IDs")
        return all_unit_ids
    
    def _collect_detailed_data_concurrently(self, all_unit_ids: List[int]) -> List[Dict[str, Any]]:
        """Phase 2: Collect detailed data concurrently"""
        self.logger.info(f"Phase 2 - Starting concurrent detailed data collection for {len(all_unit_ids)} units")
        self.logger.info(f"Using {self.max_workers} concurrent workers")
        
        all_detailed_units = []
        total_collected = 0
        total_failed = 0
        progress_lock = threading.Lock()
        
        def collect_unit_worker(unit_id: int) -> Optional[Dict[str, Any]]:
            """Worker function to collect data for a single unit"""
            nonlocal total_collected, total_failed
            
            try:
                # Get thread-local API client
                if not hasattr(self.thread_local, 'api_client'):
                    self.thread_local.api_client = IFRCAPIClient(
                        os.path.join(self.project_root, "config.yaml")
                    )
                
                detailed_unit = self.get_unit_details_thread_safe(unit_id, self.thread_local.api_client)
                
                if detailed_unit:
                    with progress_lock:
                        total_collected += 1
                        
                        # Show sample of first detailed unit
                        if total_collected == 1:
                            self.logger.info(f"Sample detailed unit structure: {list(detailed_unit.keys())}")
                            unit_name = detailed_unit.get('local_branch_name', detailed_unit.get('english_branch_name', 'Unknown'))
                            country_name = detailed_unit.get('country_details', {}).get('name', 'Unknown')
                            self.logger.info(f"Sample detailed unit: ID={unit_id}, Name={unit_name}, Country={country_name}")
                        
                        # Progress logging every 50 successful collections
                        if total_collected % 50 == 0:
                            total_attempts = total_collected + total_failed
                            success_rate = (total_collected / total_attempts) * 100 if total_attempts > 0 else 0
                            self.logger.info(f"Phase 2 - Progress: {total_collected} collected, {total_failed} failed ({success_rate:.1f}% success rate)")
                    
                    return detailed_unit
                else:
                    with progress_lock:
                        total_failed += 1
                    return None
                    
            except Exception as e:
                with progress_lock:
                    total_failed += 1
                self.logger.debug(f"Worker error for unit {unit_id}: {str(e)}")
                return None
        
        # Execute concurrent collection
        with ThreadPoolExecutor(max_workers=self.max_workers) as executor:
            # Submit all tasks
            future_to_unit_id = {executor.submit(collect_unit_worker, unit_id): unit_id for unit_id in all_unit_ids}
            
            # Collect results as they complete
            for future in as_completed(future_to_unit_id):
                unit_id = future_to_unit_id[future]
                try:
                    result = future.result()
                    if result:
                        all_detailed_units.append(result)
                except Exception as e:
                    self.logger.error(f"Future exception for unit {unit_id}: {str(e)}")
                    total_failed += 1
        
        self.logger.info(f"Phase 2 Complete - Collected {total_collected} detailed units, {total_failed} failed")
        return all_detailed_units
    
    def _split_units_into_chunks(self, all_detailed_units: List[Dict[str, Any]]) -> Dict[str, List[Dict[str, Any]]]:
        """Split units into chunks for file storage"""
        units_by_chunk = {}
        num_chunks = (len(all_detailed_units) + self.units_per_file - 1) // self.units_per_file
        
        for i in range(num_chunks):
            start_idx = i * self.units_per_file
            end_idx = min((i + 1) * self.units_per_file, len(all_detailed_units))
            chunk_units = all_detailed_units[start_idx:end_idx]
            
            chunk_key = f"chunk_{i+1:02d}"
            units_by_chunk[chunk_key] = chunk_units
        
        return units_by_chunk
    
    def get_unit_details_thread_safe(self, unit_id: int, api_client: IFRCAPIClient) -> Optional[Dict[str, Any]]:
        """Thread-safe version of get_unit_details"""
        try:
            detail_endpoint = f"{api_client.endpoints['public_local_units']}{unit_id}/"
            response = api_client.make_request(detail_endpoint, params={'format': 'json'})
            return response
        except Exception as e:
            return None

    def get_unit_details(self, unit_id: int) -> Optional[Dict[str, Any]]:
        """
        Get detailed data for a specific public local unit using detail API.
        
        Args:
            unit_id: ID of the unit to get details for
            
        Returns:
            Dictionary containing detailed unit data, or None if failed
        """
        try:
            # Construct detail endpoint for specific unit
            detail_endpoint = f"{self.api_client.endpoints['public_local_units']}{unit_id}/"
            
            # Make request to detail API
            response = self.api_client.make_request(detail_endpoint, params={'format': 'json'})
            
            return response
            
        except Exception as e:
            self.logger.error(f"Error fetching details for unit {unit_id}: {str(e)}")
            return None
    
    def save_units_by_chunk(self, units_data: Dict[str, Any]) -> List[str]:
        """
        Save units data to separate JSON files by chunk (1000 units per file).
        
        Args:
            units_data: Units data organized by chunks
            
        Returns:
            List of paths to saved files
        """
        units_by_chunk = units_data.get('units_by_chunk', {})
        saved_files = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        # Save each chunk to separate files
        for chunk_key, chunk_units in units_by_chunk.items():
            filename = f"raw_public_local_units_{chunk_key}_{timestamp}.json"
            file_path = os.path.join(self.raw_data_path, filename)
            
            # Create chunk-specific data structure
            chunk_data = {
                'metadata': {
                    **units_data['metadata'],
                    'chunk_id': chunk_key,
                    'units_in_chunk': len(chunk_units),
                    'file_created': datetime.now().isoformat(),
                    'data_type': 'public_local_units_by_count'
                },
                'public_local_units': chunk_units
            }
            
            save_json(chunk_data, file_path)
            saved_files.append(file_path)
            self.logger.info(f"Chunk {chunk_key} saved to: {file_path} ({len(chunk_units)} units)")
        
        # Create a summary index file
        index_filename = f"raw_public_local_units_index_{timestamp}.json"
        index_file_path = os.path.join(self.raw_data_path, index_filename)
        
        index_data = {
            'metadata': {
                **units_data['metadata'],
                'split_by_count': True,
                'data_type': 'public_local_units_index',
                'total_files': len(saved_files),
                'chunks_created': list(units_by_chunk.keys()),
                'index_created': datetime.now().isoformat()
            },
            'files': [
                {
                    'chunk_id': chunk_key,
                    'file_path': os.path.basename(file_path),
                    'unit_count': len(chunk_units),
                    'data_type': 'public_local_units_by_count'
                }
                for chunk_key, chunk_units, file_path in 
                [(chunk, units_by_chunk[chunk], file_path) for chunk, file_path in 
                 zip(units_by_chunk.keys(), saved_files)]
            ]
        }
        
        save_json(index_data, index_file_path)
        saved_files.append(index_file_path)
        self.logger.info(f"Index file created: {index_file_path}")
        
        return saved_files
    
    def run_collection(self) -> List[str]:
        """
        Run the complete public local units collection process.
        
        Returns:
            List of paths to saved files
        """
        self.logger.info("Starting IFRC Public Local Units Collection Process")
        
        try:
            # Collect units organized by count (chunks)
            units_data = self.collect_public_local_units_by_count()
            
            # Save data split by chunks
            saved_files = self.save_units_by_chunk(units_data)
            
            self.logger.info(f"Public local units collection process completed successfully")
            self.logger.info(f"Files created: {len(saved_files)}")
            for file_path in saved_files:
                self.logger.info(f"  - {os.path.basename(file_path)}")
            
            return saved_files
            
        except Exception as e:
            self.logger.error(f"Error in public local units collection process: {str(e)}")
            raise


def main():
    """Main function to run public local units collection."""
    collector = PublicLocalUnitCollector()
    saved_files = collector.run_collection()
    
    print("\nPublic Local Units Collection Completed!")
    print(f"Created {len(saved_files)} files:")
    for file_path in saved_files:
        print(f"  - {os.path.basename(file_path)}")


if __name__ == "__main__":
    main()