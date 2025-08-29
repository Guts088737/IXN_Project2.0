import os
import glob
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Any, Optional

from src.common.utils import setup_logging, ensure_directory


class EventDistrictLinker:
    """Link events with district information and create simplified expanded dataset."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('event_district_linker')
        
        # Data paths
        self.features_data_path = os.path.join(self.project_root, "data", "features")
        self.output_path = os.path.join(self.features_data_path, "event_district_links")
        
        # Ensure output directory exists
        ensure_directory(self.output_path)
    
    def _find_latest_file(self, pattern: str, directory: str) -> Optional[str]:
        """Find the most recent file matching the pattern."""
        files = glob.glob(os.path.join(directory, pattern))
        if not files:
            return None
        return max(files, key=os.path.getmtime)
    
    def load_input_data(self) -> tuple:
        """Load the required CSV files and raw districts JSON."""
        self.logger.info("Loading input files...")
        
        # Load processed_events from data/processed/processed_events/
        events_dir = os.path.join(self.project_root, "data", "processed", "processed_events")
        events_pattern = "processed_events_*.csv"
        events_file = self._find_latest_file(events_pattern, events_dir)
        if not events_file:
            raise FileNotFoundError(f"No file matching {events_pattern} found in {events_dir}")
        
        # Load processed_predicted_events from data/processed/processed_predicted_events/
        pred_dir = os.path.join(self.project_root, "data", "processed", "processed_predicted_events")
        pred_pattern = "processed_predicted_events_*.csv"
        pred_file = self._find_latest_file(pred_pattern, pred_dir)
        if not pred_file:
            raise FileNotFoundError(f"No file matching {pred_pattern} found in {pred_dir}")
        
        # Load district_spatial_index
        district_dir = os.path.join(self.features_data_path, "district_index")
        district_pattern = "district_spatial_index_*.csv"
        district_file = self._find_latest_file(district_pattern, district_dir)
        if not district_file:
            raise FileNotFoundError(f"No file matching {district_pattern} found in {district_dir}")
        
        # Load raw districts JSON for country_iso3 mapping
        raw_districts_dir = os.path.join(self.project_root, "data", "raw", "districts")
        raw_districts_pattern = "raw_districts_*.json"
        raw_districts_file = self._find_latest_file(raw_districts_pattern, raw_districts_dir)
        if not raw_districts_file:
            raise FileNotFoundError(f"No file matching {raw_districts_pattern} found in {raw_districts_dir}")
        
        self.logger.info(f"Loading events: {os.path.basename(events_file)}")
        events_df = pd.read_csv(events_file)
        
        self.logger.info(f"Loading predicted events: {os.path.basename(pred_file)}")
        pred_df = pd.read_csv(pred_file)
        
        self.logger.info(f"Loading districts: {os.path.basename(district_file)}")
        districts_df = pd.read_csv(district_file)
        
        self.logger.info(f"Loading raw districts: {os.path.basename(raw_districts_file)}")
        import json
        with open(raw_districts_file, 'r', encoding='utf-8') as f:
            raw_districts_data = json.load(f)
        raw_districts_list = raw_districts_data.get('districts', [])
        
        self.logger.info(f"Loaded {len(events_df)} historical events")
        self.logger.info(f"Loaded {len(pred_df)} predicted events")
        self.logger.info(f"Loaded {len(districts_df)} spatial districts")
        self.logger.info(f"Loaded {len(raw_districts_list)} raw districts")
        
        return events_df, pred_df, districts_df, raw_districts_list
    
    def _split_district_codes(self, district_codes_str: str) -> List[str]:
        """Split district codes string into list."""
        if pd.isna(district_codes_str) or district_codes_str == '':
            return []
        
        # Handle different possible formats
        if isinstance(district_codes_str, str):
            # Remove brackets and quotes if present
            cleaned = district_codes_str.strip("[]'\"")
            # Split by comma and clean each code
            codes = [code.strip().strip("'\"") for code in cleaned.split(',')]
            return [code for code in codes if code]  # Remove empty strings
        
        return []
    
    def create_district_lookup(self, districts_df: pd.DataFrame, raw_districts_list: List[Dict[str, Any]]) -> Dict[str, Dict[str, Any]]:
        """Create district lookup dictionary with country_iso3 from raw districts."""
        district_lookup = {}
        
        # First, create country_iso3 mapping from raw districts
        code_to_iso3 = {}
        for district in raw_districts_list:
            code = district.get('code')
            country_iso3 = district.get('country_iso3')
            if code and country_iso3:
                code_to_iso3[code] = country_iso3
        
        # Create comprehensive lookup with spatial and country info
        for _, district in districts_df.iterrows():
            code = district.get('District_code')
            if code:
                district_lookup[code] = {
                    'centroid_lon': district.get('Centroid_lon'),
                    'centroid_lat': district.get('Centroild_lat'),  # Note: keeping original typo
                    'country_iso3': code_to_iso3.get(code)  # Get from raw districts
                }
        
        self.logger.info(f"Created district lookup for {len(district_lookup)} districts")
        iso3_matches = sum(1 for d in district_lookup.values() if d.get('country_iso3'))
        self.logger.info(f"Found country_iso3 for {iso3_matches} districts")
        
        return district_lookup
    
    def expand_events_by_districts(self, df: pd.DataFrame, district_lookup: Dict[str, Dict[str, Any]], is_forecast: bool = False) -> pd.DataFrame:
        """Expand events by splitting district_codes into separate rows - simplified version."""
        self.logger.info("Expanding events by district codes...")
        
        expanded_rows = []
        
        # Define the 10 required columns (added country_iso3)
        required_columns = [
            'event_id', 'region', 'country_iso3', 'n_districts_affected', 'district_codes', 
            'is_district_missing', 'link_method', 'district_centroid_lon', 'district_centroid_lat',
            'is_forecast'
        ]
        
        for idx, row in df.iterrows():
            district_codes = self._split_district_codes(row.get('district_codes', ''))
            
            if not district_codes:
                # No district codes - create single row with None values
                expanded_row = {
                    'event_id': row.get('event_id'),
                    'region': row.get('region'),
                    'country_iso3': None,
                    'n_districts_affected': 0,
                    'district_codes': None,
                    'is_district_missing': row.get('is_district_missing', 1),
                    'link_method': 'by_country',
                    'district_centroid_lon': None,
                    'district_centroid_lat': None,
                    'is_forecast': 1 if is_forecast else 0
                }
                expanded_rows.append(expanded_row)
                continue
            
            n_districts = len(district_codes)
            
            # Create one row per district code
            for district_code in district_codes:
                # Determine link_method
                is_missing = row.get('is_district_missing', 0)
                link_method = 'by_country' if is_missing == 1 else 'by_code'
                
                # Get district info from lookup
                district_info = district_lookup.get(district_code, {})
                centroid_lon = district_info.get('centroid_lon')
                centroid_lat = district_info.get('centroid_lat')
                country_iso3 = district_info.get('country_iso3')
                
                expanded_row = {
                    'event_id': row.get('event_id'),
                    'region': row.get('region'),
                    'country_iso3': country_iso3,
                    'n_districts_affected': n_districts,
                    'district_codes': district_code,  # Single district code per row
                    'is_district_missing': is_missing,
                    'link_method': link_method,
                    'district_centroid_lon': centroid_lon,
                    'district_centroid_lat': centroid_lat,
                    'is_forecast': 1 if is_forecast else 0
                }
                expanded_rows.append(expanded_row)
        
        expanded_df = pd.DataFrame(expanded_rows)
        self.logger.info(f"Expanded {len(df)} events to {len(expanded_df)} event-district pairs")
        
        return expanded_df
    
    def process_combined_dataset(self, events_df: pd.DataFrame, pred_df: pd.DataFrame, districts_df: pd.DataFrame, raw_districts_list: List[Dict[str, Any]]) -> pd.DataFrame:
        """Process and combine both historical and predicted events."""
        self.logger.info("Processing combined events dataset...")
        
        # Create district lookup with country_iso3
        district_lookup = self.create_district_lookup(districts_df, raw_districts_list)
        
        # Process historical events (is_forecast = False)
        hist_expanded = self.expand_events_by_districts(events_df, district_lookup, is_forecast=False)
        
        # Process predicted events (is_forecast = True)
        pred_expanded = self.expand_events_by_districts(pred_df, district_lookup, is_forecast=True)
        
        # Combine both datasets
        combined_df = pd.concat([hist_expanded, pred_expanded], ignore_index=True)
        
        self.logger.info(f"Combined dataset has {len(combined_df)} rows")
        self.logger.info(f"Historical events: {len(hist_expanded)} rows")
        self.logger.info(f"Predicted events: {len(pred_expanded)} rows")
        
        return combined_df
    
    def save_combined_data(self, combined_df: pd.DataFrame) -> str:
        """Save the combined linked dataset to CSV file."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        filename = f"linked_events_{timestamp}.csv"
        file_path = os.path.join(self.output_path, filename)
        combined_df.to_csv(file_path, index=False, encoding='utf-8')
        
        self.logger.info(f"Saved combined events: {filename}")
        self.logger.info(f"File size: {os.path.getsize(file_path)} bytes")
        self.logger.info(f"Total rows: {len(combined_df)}")
        
        # Log sample of final structure
        if not combined_df.empty:
            self.logger.info("Sample of linked events structure:")
            sample_cols = ['event_id', 'region', 'country_iso3', 'district_codes', 'link_method', 
                          'n_districts_affected', 'district_centroid_lon', 'district_centroid_lat', 'is_forecast']
            if not combined_df.empty:
                self.logger.info(f"First row: {dict(combined_df[sample_cols].iloc[0])}")
        
        # Log statistics
        by_code_count = (combined_df['link_method'] == 'by_code').sum()
        by_country_count = (combined_df['link_method'] == 'by_country').sum()
        historical_count = (combined_df['is_forecast'] == 0).sum()
        forecast_count = (combined_df['is_forecast'] == 1).sum()
        country_iso3_matches = combined_df['country_iso3'].notna().sum()
        
        self.logger.info(f"Links by_code: {by_code_count}, by_country: {by_country_count}")
        self.logger.info(f"Historical events: {historical_count}, Forecast events: {forecast_count}")
        self.logger.info(f"Events with country_iso3: {country_iso3_matches}/{len(combined_df)}")
        
        return file_path
    
    def link_events_with_districts(self) -> str:
        """Main method to link events with districts."""
        self.logger.info("Starting simplified event-district linking process...")
        
        try:
            # Load input data (now includes raw districts)
            events_df, pred_df, districts_df, raw_districts_list = self.load_input_data()
            
            # Process and combine datasets
            combined_df = self.process_combined_dataset(events_df, pred_df, districts_df, raw_districts_list)
            
            # Save results
            file_path = self.save_combined_data(combined_df)
            
            self.logger.info("Event-district linking completed successfully!")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in event-district linking: {e}")
            raise


def main():
    """Main function to run event-district linking."""
    linker = EventDistrictLinker()
    
    try:
        file_path = linker.link_events_with_districts()
        
        print("\nEvent-District Linking Completed!")
        print(f"Combined events saved to: {os.path.basename(file_path)}")
        
    except Exception as e:
        print(f"\nEvent-district linking failed: {e}")


if __name__ == "__main__":
    main()