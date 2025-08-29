import os
import json
import glob
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, Any, List, Optional

from src.common.utils import save_json, setup_logging, ensure_directory, load_json


class PredictedEventsEncoder:
    """Encoder for IFRC predicted events data with feature encoding and missing value handling."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('preprocessing')
        
        # Data paths
        self.interim_data_path = os.path.join(self.project_root, "data", "interim", "preprocessing_predicted_events")
        self.processed_data_path = os.path.join(self.project_root, "data", "processed", "processed_predicted_events")
        self.raw_data_path = os.path.join(self.project_root, "data", "raw")
        
        # Ensure output directory exists
        ensure_directory(self.processed_data_path)
        
        # Load reference data
        self.disaster_types_map = self._load_disaster_types_map()
        
    def _load_disaster_types_map(self) -> Dict[str, int]:
        """Load disaster types mapping from name to ID for one-hot encoding."""
        try:
            disaster_types_files = glob.glob(os.path.join(self.raw_data_path, "disaster_types", "raw_disaster_types_*.json"))
            if not disaster_types_files:
                self.logger.warning("No disaster types file found")
                return {}
            
            # Load the most recent disaster types file
            disaster_types_file = max(disaster_types_files, key=os.path.getmtime)
            disaster_types_data = load_json(disaster_types_file)
            
            name_to_id = {}
            for dtype in disaster_types_data.get('disaster_types', []):
                name = dtype.get('name')
                dtype_id = dtype.get('id')
                if name and dtype_id is not None:
                    name_to_id[name] = dtype_id
            
            self.logger.info(f"Loaded {len(name_to_id)} disaster types for encoding")
            self.logger.info(f"Disaster types: {list(name_to_id.keys())}")
            return name_to_id
            
        except Exception as e:
            self.logger.error(f"Error loading disaster types map: {e}")
            return {}
    
    def _load_preprocessed_predicted_events(self) -> List[Dict[str, Any]]:
        """Load all preprocessed predicted events data."""
        all_events = []
        
        # Find all preprocessing_predicted_events files
        preprocessing_files = glob.glob(os.path.join(self.interim_data_path, "preprocessing_predicted_events_*.json"))
        
        if not preprocessing_files:
            self.logger.warning("No preprocessing predicted events files found")
            return []
        
        for file_path in preprocessing_files:
            try:
                data = load_json(file_path)
                events = data.get('processed_events', [])
                all_events.extend(events)
                self.logger.info(f"Loaded {len(events)} events from {os.path.basename(file_path)}")
                
            except Exception as e:
                self.logger.error(f"Error loading file {file_path}: {e}")
                continue
        
        self.logger.info(f"Total predicted events loaded: {len(all_events)}")
        return all_events
    
    def _encode_disaster_type(self, df: pd.DataFrame) -> pd.DataFrame:
        """Encode disaster_type using one-hot encoding based on disaster types mapping."""
        encoded_df = df.copy()
        
        if 'disaster_type' not in encoded_df.columns:
            self.logger.warning("disaster_type column not found")
            return encoded_df
        
        self.logger.info(f"Encoding disaster_type with {len(self.disaster_types_map)} types")
        unique_values = encoded_df['disaster_type'].unique()
        self.logger.info(f"Unique disaster_type values in data: {unique_values}")
        
        # Create one-hot columns for each disaster type
        for name, dtype_id in self.disaster_types_map.items():
            encoded_df[f'disaster_type_{dtype_id}'] = (encoded_df['disaster_type'] == name).astype(int)
            self.logger.debug(f"Created column disaster_type_{dtype_id} for {name}")
        
        # Drop original column
        encoded_df = encoded_df.drop('disaster_type', axis=1)
        self.logger.info("Dropped original disaster_type column")
        
        return encoded_df
    
    def _encode_country_frequency(self, df: pd.DataFrame) -> pd.DataFrame:
        """Encode country using frequency encoding."""
        encoded_df = df.copy()
        
        if 'country' not in encoded_df.columns:
            self.logger.warning("country column not found")
            return encoded_df
        
        # Country frequency encoding
        country_freq = encoded_df['country'].value_counts()
        self.logger.info(f"Country frequency encoding. Top countries: {country_freq.head()}")
        
        encoded_df['event_country_frequency'] = encoded_df['country'].map(country_freq)
        encoded_df = encoded_df.drop('country', axis=1)
        self.logger.info("Applied event country frequency encoding and dropped original column")
        
        return encoded_df
    
    def _encode_severity_level(self, df: pd.DataFrame) -> pd.DataFrame:
        """Encode severity_level_display using one-hot encoding."""
        encoded_df = df.copy()
        
        if 'severity_level_display' not in encoded_df.columns:
            self.logger.warning("severity_level_display column not found")
            return encoded_df
        
        # Get unique severity levels (should be mostly null for predicted events)
        unique_severities = encoded_df['severity_level_display'].dropna().unique()
        self.logger.info(f"Unique severity levels: {unique_severities}")
        
        # Create one-hot columns for each severity level (if any)
        for severity in unique_severities:
            if pd.notna(severity):  # Skip NaN values
                column_name = f'severity_level_{severity.lower().replace(" ", "_")}'
                encoded_df[column_name] = (encoded_df['severity_level_display'] == severity).astype(int)
                self.logger.debug(f"Created column {column_name}")
        
        # For consistency with historical events, create standard severity columns if they don't exist
        standard_severities = ['yellow', 'orange', 'red']
        for severity in standard_severities:
            column_name = f'severity_level_{severity}'
            if column_name not in encoded_df.columns:
                encoded_df[column_name] = 0  # All zeros for predicted events
                self.logger.debug(f"Created standard column {column_name} with zeros")
        
        # Drop original column
        encoded_df = encoded_df.drop('severity_level_display', axis=1)
        self.logger.info("Dropped original severity_level_display column")
        
        return encoded_df
    
    def _handle_binary_flags(self, df: pd.DataFrame) -> pd.DataFrame:
        """Handle binary flag fields - keep as single column with 0/1 values."""
        encoded_df = df.copy()
        
        # Handle is_forecast - should be single column with 1 for predicted events
        if 'is_forecast' in encoded_df.columns:
            # Ensure all values are 1 for predicted events
            encoded_df['is_forecast'] = 1
            self.logger.info("Set is_forecast to 1 for all predicted events")
        
        # Handle is_district_missing - should be single column with 0/1 values
        if 'is_district_missing' in encoded_df.columns:
            # Keep as is - already set correctly in preprocessing
            encoded_df['is_district_missing'] = encoded_df['is_district_missing'].astype(int)
            self.logger.info("Kept is_district_missing as binary column")
        
        return encoded_df
    
    def _encode_alert_type(self, df: pd.DataFrame) -> pd.DataFrame:
        """Encode alert_type using one-hot encoding."""
        encoded_df = df.copy()
        
        if 'alert_type' not in encoded_df.columns:
            self.logger.warning("alert_type column not found")
            return encoded_df
        
        # Get unique alert types
        unique_alerts = encoded_df['alert_type'].dropna().unique()
        self.logger.info(f"Unique alert types: {unique_alerts}")
        
        # Define the three alert types
        alert_types = ['green', 'orange', 'red']
        
        # Create one-hot columns for each alert type
        for alert in alert_types:
            # Case-insensitive comparison
            encoded_df[f'alert_type_{alert}'] = (encoded_df['alert_type'].str.lower() == alert).astype(int)
            self.logger.debug(f"Created column alert_type_{alert}")
        
        # Drop original column
        encoded_df = encoded_df.drop('alert_type', axis=1)
        self.logger.info("Encoded alert_type and dropped original column")
        
        return encoded_df
    
    def _handle_numeric_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """Handle numeric fields, setting missing values to 0."""
        encoded_df = df.copy()
        
        numeric_fields = [
            'n_districts_affected', 'num_affected', 'appeal_num_beneficiaries',
            'appeal_amount_requested', 'appeal_amount_funded', 'num_injured',
            'num_dead', 'num_missing', 'num_displaced', 'num_assisted',
            'num_localstaff', 'num_volunteers', 'num_expats_delegates',
            'epi_num_dead', 'epi_cases', 'epi_suspected_cases', 'epi_probable_cases',
            'epi_confirmed_cases', 'epi_cases_since_last_fr', 'epi_deaths_since_last_fr',
            'num_rdrt', 'num_fact', 'num_ifrc_staff', 'eru_basic_health_care_units',
            'eru_deployment_hospital_units'
        ]
        
        for field in numeric_fields:
            if field in encoded_df.columns:
                # Convert to numeric and fill NaN with 0
                encoded_df[field] = pd.to_numeric(encoded_df[field], errors='coerce').fillna(0)
                self.logger.debug(f"Processed numeric field: {field}")
        
        self.logger.info(f"Processed {len([f for f in numeric_fields if f in encoded_df.columns])} numeric fields")
        return encoded_df
    
    def _handle_datetime_field(self, df: pd.DataFrame) -> pd.DataFrame:
        """Handle datetime fields."""
        encoded_df = df.copy()
        
        datetime_fields = ['disaster_start_time', 'disaster_end_time']
        
        for field in datetime_fields:
            if field in encoded_df.columns:
                try:
                    encoded_df[field] = pd.to_datetime(encoded_df[field], errors='coerce')
                    self.logger.info(f"Converted {field} to datetime format")
                    
                    # Log some statistics
                    valid_dates = encoded_df[field].notna().sum()
                    total_records = len(encoded_df)
                    self.logger.info(f"Valid {field}: {valid_dates}/{total_records} ({valid_dates/total_records*100:.1f}%)")
                    
                except Exception as e:
                    self.logger.error(f"Error converting {field}: {e}")
        
        return encoded_df
    
    def encode_data(self, data: List[Dict[str, Any]]) -> pd.DataFrame:
        """Main encoding function."""
        if not data:
            self.logger.warning("No data to encode")
            return pd.DataFrame()
        
        self.logger.info(f"Starting encoding for {len(data)} predicted events")
        
        # Convert to DataFrame
        df = pd.DataFrame(data)
        self.logger.info(f"After DataFrame creation: {df.shape}")
        self.logger.info(f"Columns: {list(df.columns)}")
        
        # Apply encoding steps
        self.logger.info("Encoding disaster types...")
        df = self._encode_disaster_type(df)
        self.logger.info(f"After disaster type encoding: {df.shape}")
        
        self.logger.info("Encoding country frequency...")
        df = self._encode_country_frequency(df)
        self.logger.info(f"After country encoding: {df.shape}")
        
        self.logger.info("Encoding severity levels...")
        df = self._encode_severity_level(df)
        self.logger.info(f"After severity encoding: {df.shape}")
        
        self.logger.info("Handling binary flags...")
        df = self._handle_binary_flags(df)
        self.logger.info(f"After binary flags handling: {df.shape}")
        
        self.logger.info("Encoding alert type...")
        df = self._encode_alert_type(df)
        self.logger.info(f"After alert type encoding: {df.shape}")
        
        self.logger.info("Handling numeric fields...")
        df = self._handle_numeric_fields(df)
        self.logger.info(f"After numeric handling: {df.shape}")
        
        self.logger.info("Handling datetime fields...")
        df = self._handle_datetime_field(df)
        self.logger.info(f"After datetime handling: {df.shape}")
        
        self.logger.info(f"Encoding completed. Final shape: {df.shape}")
        
        # Check if DataFrame is empty
        if df.empty:
            self.logger.error("DataFrame is empty after encoding!")
            return df
        
        # Show sample of encoded data
        self.logger.info("Sample of encoded data:")
        self.logger.info(f"First row sample: {dict(list(df.iloc[0].items())[:10])}")
        
        return df
    
    def save_encoded_data(self, df: pd.DataFrame) -> str:
        """Save encoded data to processed directory."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"processed_predicted_events_{timestamp}.csv"
        file_path = os.path.join(self.processed_data_path, filename)
        
        # Save as CSV for better handling of encoded features
        try:
            df.to_csv(file_path, index=False, encoding='utf-8')
            self.logger.info(f"CSV data saved to: {filename}")
            self.logger.info(f"File size: {os.path.getsize(file_path)} bytes")
            self.logger.info(f"DataFrame shape before saving: {df.shape}")
            
            # Verify the file was created and has content
            if os.path.exists(file_path) and os.path.getsize(file_path) > 0:
                self.logger.info("CSV file successfully created with content")
                
                # Read first few lines to verify
                with open(file_path, 'r', encoding='utf-8') as f:
                    first_lines = [f.readline().strip() for _ in range(3)]
                    self.logger.info(f"First 3 lines of CSV: {[line[:100]+'...' if len(line) > 100 else line for line in first_lines]}")
            else:
                self.logger.error("CSV file was not created or is empty!")
                
        except Exception as e:
            self.logger.error(f"Error saving CSV file: {e}")
            raise
        
        # Also save metadata as JSON (separate file)
        metadata_filename = f"processed_predicted_events_metadata_{timestamp}.json"
        metadata_file_path = os.path.join(self.processed_data_path, metadata_filename)
        
        metadata = {
            'encoding_date': datetime.now().isoformat(),
            'total_records': len(df),
            'total_features': len(df.columns),
            'feature_names': list(df.columns),
            'data_type': 'encoded_predicted_events',
            'csv_file': filename,
            'encoding_info': {
                'disaster_type_encoding': 'one_hot_based_on_disaster_type_ids',
                'country_encoding': 'frequency',
                'severity_level_encoding': 'one_hot_standard_columns_with_zeros',
                'is_forecast_encoding': 'binary_1_for_predicted_events',
                'is_district_missing_encoding': 'binary_0_available_1_missing',
                'alert_type_encoding': 'one_hot_green_orange_red',
                'numeric_missing': 'filled_with_0',
                'datetime_handling': 'converted_to_datetime_missing_as_nat',
                'preserved_fields': ['event_id', 'region', 'district_codes', 'disaster_start_time', 'disaster_end_time']
            }
        }
        
        save_json(metadata, metadata_file_path)
        self.logger.info(f"Metadata JSON saved to: {os.path.basename(metadata_file_path)}")
        
        return file_path
    
    def run_encoding(self) -> str:
        """Run the complete encoding process."""
        self.logger.info("Starting IFRC Predicted Events encoding process")
        
        try:
            # Load preprocessed data
            data = self._load_preprocessed_predicted_events()
            
            if not data:
                self.logger.warning("No data to encode")
                return ""
            
            # Encode data
            encoded_df = self.encode_data(data)
            
            if encoded_df.empty:
                self.logger.warning("Encoding resulted in empty DataFrame")
                return ""
            
            # Save encoded data
            file_path = self.save_encoded_data(encoded_df)
            
            self.logger.info(f"Predicted events encoding completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in predicted events encoding: {e}")
            raise


def main():
    """Main function to run predicted events encoding."""
    encoder = PredictedEventsEncoder()
    file_path = encoder.run_encoding()
    
    if file_path:
        print(f"\\nPredicted Events Encoding Completed!")
        print(f"Encoded data saved to: {os.path.basename(file_path)}")
    else:
        print(f"\\nEncoding failed or no data to process.")


if __name__ == "__main__":
    main()