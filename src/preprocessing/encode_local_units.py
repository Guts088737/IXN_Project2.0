import os
import json
import glob
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, Any, List, Optional

from src.common.utils import save_json, setup_logging, ensure_directory, load_json


class LocalUnitsEncoder:
    """Encoder for IFRC local units data with feature encoding and missing value handling."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('preprocessing')
        
        # Data paths
        self.interim_data_path = os.path.join(self.project_root, "data", "interim", "preprocessing_local_units")
        self.processed_data_path = os.path.join(self.project_root, "data", "processed", "processed_local_units")
        self.raw_data_path = os.path.join(self.project_root, "data", "raw")
        
        # Ensure output directory exists
        ensure_directory(self.processed_data_path)
        
        # Load reference data
        self.local_units_options = self._load_local_units_options()
        
        # Create option mappings for one-hot encoding
        self.option_mappings = self._create_option_mappings()
    
    def _load_local_units_options(self) -> Dict[str, Any]:
        """Load local units options data for encoding reference."""
        try:
            options_files = glob.glob(os.path.join(self.raw_data_path, "local_units_options", "raw_local_units_options_*.json"))
            if not options_files:
                self.logger.warning("No local units options file found")
                return {}
            
            # Load the most recent options file
            options_file = max(options_files, key=os.path.getmtime)
            options_data = load_json(options_file)
            
            self.logger.info(f"Loaded local units options from: {os.path.basename(options_file)}")
            return options_data.get('local_units_options', {})
            
        except Exception as e:
            self.logger.error(f"Error loading local units options: {e}")
            return {}
    
    def _create_option_mappings(self) -> Dict[str, Dict[str, int]]:
        """Create mappings from option names to IDs for one-hot encoding."""
        mappings = {}
        
        # Categories to create mappings for
        categories = [
            'functionality', 'health_facility_type', 'primary_health_care_center',
            'hospital_type', 'blood_services', 'professional_training_facilities',
            'general_medical_services', 'specialized_medical_beyond_primary_level'
        ]
        
        self.logger.info(f"Available option categories: {list(self.local_units_options.keys())}")
        
        for category in categories:
            if category in self.local_units_options:
                name_to_id = {}
                options = self.local_units_options[category]
                self.logger.info(f"Processing category '{category}' with {len(options)} options")
                
                for option in options:
                    if isinstance(option, dict) and 'name' in option and 'id' in option:
                        name_to_id[option['name']] = option['id']
                        self.logger.debug(f"  - {option['name']} -> {option['id']}")
                
                mappings[category] = name_to_id
                self.logger.info(f"Created mapping for {category}: {len(name_to_id)} options: {list(name_to_id.keys())}")
            else:
                self.logger.warning(f"Category '{category}' not found in options")
        
        self.logger.info(f"Total mappings created: {len(mappings)}")
        return mappings
    
    def _load_preprocessed_data(self) -> List[Dict[str, Any]]:
        """Load all preprocessed local units data."""
        all_units = []
        
        # Find all preprocessed files (exclude index file)
        preprocessed_files = glob.glob(os.path.join(self.interim_data_path, "preprocessing_local_units_*.json"))
        preprocessed_files = [f for f in preprocessed_files if 'index' not in os.path.basename(f)]
        
        if not preprocessed_files:
            self.logger.warning("No preprocessed local units files found")
            return []
        
        for file_path in preprocessed_files:
            try:
                data = load_json(file_path)
                units = data.get('health_care_units', [])
                all_units.extend(units)
                self.logger.info(f"Loaded {len(units)} units from {os.path.basename(file_path)}")
                
            except Exception as e:
                self.logger.error(f"Error loading file {file_path}: {e}")
                continue
        
        self.logger.info(f"Total units loaded: {len(all_units)}")
        return all_units
    
    def _encode_categorical_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """Encode categorical fields using one-hot encoding based on option mappings."""
        encoded_df = df.copy()
        self.logger.info(f"Starting categorical encoding. DataFrame shape: {encoded_df.shape}")
        self.logger.info(f"Available columns: {list(encoded_df.columns)}")
        
        # Health facility type one-hot encoding
        if 'health_facility_type' in encoded_df.columns:
            health_facility_mapping = self.option_mappings.get('health_facility_type', {})
            self.logger.info(f"Encoding health_facility_type with mapping: {health_facility_mapping}")
            
            unique_values = encoded_df['health_facility_type'].unique()
            self.logger.info(f"Unique health_facility_type values: {unique_values}")
            
            for name, facility_id in health_facility_mapping.items():
                encoded_df[f'health_facility_type_{facility_id}'] = (encoded_df['health_facility_type'] == name).astype(int)
                self.logger.debug(f"Created column health_facility_type_{facility_id}")
            
            encoded_df = encoded_df.drop('health_facility_type', axis=1)
            self.logger.info("Dropped original health_facility_type column")
        else:
            self.logger.warning("health_facility_type column not found")
        
        # Functionality one-hot encoding
        if 'functionality_details' in encoded_df.columns:
            functionality_mapping = self.option_mappings.get('functionality', {})
            self.logger.info(f"Encoding functionality_details with mapping: {functionality_mapping}")
            
            unique_values = encoded_df['functionality_details'].unique()
            self.logger.info(f"Unique functionality_details values: {unique_values}")
            
            for name, func_id in functionality_mapping.items():
                encoded_df[f'functionality_{func_id}'] = (encoded_df['functionality_details'] == name).astype(int)
                self.logger.debug(f"Created column functionality_{func_id}")
            
            encoded_df = encoded_df.drop('functionality_details', axis=1)
            self.logger.info("Dropped original functionality_details column")
        else:
            self.logger.warning("functionality_details column not found")
        
        # Country frequency encoding
        if 'country' in encoded_df.columns:
            country_freq = encoded_df['country'].value_counts()
            self.logger.info(f"Country frequency encoding. Top countries: {country_freq.head()}")
            
            encoded_df['unit_country_frequency'] = encoded_df['country'].map(country_freq)
            encoded_df = encoded_df.drop('country', axis=1)
            self.logger.info("Applied unit country frequency encoding and dropped original column")
        else:
            self.logger.warning("country column not found")
        
        self.logger.info(f"Categorical encoding completed. New shape: {encoded_df.shape}")
        return encoded_df
    
    def _encode_list_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """Encode list fields using one-hot encoding for each item."""
        encoded_df = df.copy()
        self.logger.info(f"Starting list fields encoding. DataFrame shape: {encoded_df.shape}")
        
        # List fields to encode
        list_fields = [
            ('general_medical_services_details', 'general_medical_services'),
            ('specialized_medical_beyond_primary_level_details', 'specialized_medical_beyond_primary_level'),
            ('blood_services_details', 'blood_services'),
            ('hospital_type_details', 'hospital_type'),
            ('primary_health_care_center_details', 'primary_health_care_center'),
            ('professional_training_facilities_details', 'professional_training_facilities')
        ]
        
        for field_name, mapping_key in list_fields:
            if field_name in encoded_df.columns:
                self.logger.info(f"Processing field '{field_name}' with mapping key '{mapping_key}'")
                
                if mapping_key in self.option_mappings:
                    mapping = self.option_mappings[mapping_key]
                    self.logger.info(f"Found mapping with {len(mapping)} options: {list(mapping.keys())}")
                    
                    # Create binary columns for each option
                    for name, option_id in mapping.items():
                        encoded_df[f'{mapping_key}_{option_id}'] = 0
                        self.logger.debug(f"Created column {mapping_key}_{option_id}")
                    
                    # Show sample of field values
                    sample_values = encoded_df[field_name].head(3).tolist()
                    self.logger.info(f"Sample {field_name} values: {sample_values}")
                    
                    # Fill in the binary columns based on list contents
                    processed_count = 0
                    for idx, row in encoded_df.iterrows():
                        field_value = row[field_name]
                        
                        if field_name == 'hospital_type_details':
                            # Single value field
                            if pd.notna(field_value) and field_value in mapping:
                                option_id = mapping[field_value]
                                encoded_df.at[idx, f'{mapping_key}_{option_id}'] = 1
                                processed_count += 1
                        else:
                            # List field
                            if isinstance(field_value, list):
                                for item in field_value:
                                    if item in mapping:
                                        option_id = mapping[item]
                                        encoded_df.at[idx, f'{mapping_key}_{option_id}'] = 1
                                        processed_count += 1
                    
                    self.logger.info(f"Processed {processed_count} items for field '{field_name}'")
                    
                    # Drop original field
                    encoded_df = encoded_df.drop(field_name, axis=1)
                    self.logger.info(f"Dropped original column '{field_name}'")
                else:
                    self.logger.warning(f"No mapping found for '{mapping_key}'")
            else:
                self.logger.warning(f"Field '{field_name}' not found in DataFrame")
        
        self.logger.info(f"List fields encoding completed. New shape: {encoded_df.shape}")
        return encoded_df
    
    def _handle_location_coordinates(self, df: pd.DataFrame) -> pd.DataFrame:
        """Split location into lon, lat columns and handle invalid coordinates."""
        encoded_df = df.copy()
        
        if 'location' in encoded_df.columns:
            # Initialize lon and lat columns
            encoded_df['lon'] = np.nan
            encoded_df['lat'] = np.nan
            
            for idx, row in encoded_df.iterrows():
                location = row['location']
                if isinstance(location, list) and len(location) == 2:
                    try:
                        lon, lat = float(location[0]), float(location[1])
                        
                        # Check for valid coordinate ranges
                        if -180 <= lon <= 180 and -90 <= lat <= 90:
                            encoded_df.at[idx, 'lon'] = lon
                            encoded_df.at[idx, 'lat'] = lat
                        else:
                            # Invalid coordinates, keep as NaN
                            pass
                    except (ValueError, TypeError):
                        # Invalid coordinate format, keep as NaN
                        pass
            
            # Drop original location column
            encoded_df = encoded_df.drop('location', axis=1)
        
        return encoded_df
    
    def _handle_boolean_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """Convert boolean fields to 0/1, treating missing as 0."""
        encoded_df = df.copy()
        
        boolean_fields = [
            'is_warehousing', 'is_cold_chain', 'is_in_patient_capacity',
            'is_isolation_rooms_wards', 'is_teaching_hospital', 'validated'
        ]
        
        for field in boolean_fields:
            if field in encoded_df.columns:
                # First fill NaN with False, then convert to int
                encoded_df[field] = encoded_df[field].fillna(False)
                # Convert True/False to 1/0
                encoded_df[field] = encoded_df[field].astype(bool).astype(int)
        
        return encoded_df
    
    def _handle_numeric_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """Handle numeric fields, setting missing values to 0."""
        encoded_df = df.copy()
        
        numeric_fields = [
            'total_number_of_human_resource', 'general_practitioner', 'specialist',
            'residents_doctor', 'nurse', 'dentist', 'nursing_aid', 'midwife',
            'maximum_capacity', 'number_of_isolation_rooms'
        ]
        
        for field in numeric_fields:
            if field in encoded_df.columns:
                # Convert to numeric and fill NaN with 0
                encoded_df[field] = pd.to_numeric(encoded_df[field], errors='coerce').fillna(0)
        
        return encoded_df
    
    def _remove_non_encoded_fields(self, df: pd.DataFrame) -> pd.DataFrame:
        """Remove fields that should not be encoded."""
        encoded_df = df.copy()
        
        # Fields to keep as-is (not encode)
        keep_as_is = ['local_branch_name', 'type', 'address_loc']
        
        return encoded_df
    
    def encode_data(self, data: List[Dict[str, Any]]) -> pd.DataFrame:
        """Main encoding function."""
        if not data:
            self.logger.warning("No data to encode")
            return pd.DataFrame()
        
        self.logger.info(f"Starting encoding for {len(data)} units")
        
        # Convert to DataFrame
        df = pd.DataFrame(data)
        self.logger.info(f"After DataFrame creation: {df.shape}")
        
        # Apply encoding steps
        self.logger.info("Encoding categorical fields...")
        df = self._encode_categorical_fields(df)
        self.logger.info(f"After categorical encoding: {df.shape}")
        
        self.logger.info("Encoding list fields...")
        df = self._encode_list_fields(df)
        self.logger.info(f"After list fields encoding: {df.shape}")
        
        self.logger.info("Handling location coordinates...")
        df = self._handle_location_coordinates(df)
        self.logger.info(f"After location handling: {df.shape}")
        
        self.logger.info("Converting boolean fields...")
        df = self._handle_boolean_fields(df)
        self.logger.info(f"After boolean conversion: {df.shape}")
        
        self.logger.info("Handling numeric fields...")
        df = self._handle_numeric_fields(df)
        self.logger.info(f"After numeric handling: {df.shape}")
        
        self.logger.info("Finalizing encoded data...")
        df = self._remove_non_encoded_fields(df)
        self.logger.info(f"After finalization: {df.shape}")
        
        self.logger.info(f"Encoding completed. Final shape: {df.shape}")
        
        # Check if DataFrame is empty
        if df.empty:
            self.logger.error("DataFrame is empty after encoding!")
            return df
        
        # Show sample of encoded data
        self.logger.info("Sample of encoded data:")
        self.logger.info(f"First row: {df.iloc[0].to_dict()}")
        
        return df
    
    def save_encoded_data(self, df: pd.DataFrame) -> str:
        """Save encoded data to processed directory."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"processed_local_units_{timestamp}.csv"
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
                    self.logger.info(f"First 3 lines of CSV: {first_lines}")
            else:
                self.logger.error("CSV file was not created or is empty!")
                
        except Exception as e:
            self.logger.error(f"Error saving CSV file: {e}")
            raise
        
        # Also save metadata as JSON (separate file)
        metadata_filename = f"processed_local_units_metadata_{timestamp}.json"
        metadata_file_path = os.path.join(self.processed_data_path, metadata_filename)
        
        metadata = {
            'encoding_date': datetime.now().isoformat(),
            'total_records': len(df),
            'total_features': len(df.columns),
            'feature_names': list(df.columns),
            'data_type': 'encoded_local_units',
            'csv_file': filename,
            'encoding_info': {
                'categorical_encoding': 'one_hot_based_on_options',
                'country_encoding': 'frequency',
                'boolean_encoding': '0_1_with_missing_as_0',
                'numeric_missing': 'filled_with_0',
                'location_encoding': 'split_to_lon_lat',
                'list_fields': 'one_hot_per_item'

            }
        }
        
        save_json(metadata, metadata_file_path)
        self.logger.info(f"Metadata JSON saved to: {os.path.basename(metadata_file_path)}")
        
        return file_path
    
    def run_encoding(self) -> str:
        """Run the complete encoding process."""
        self.logger.info("Starting IFRC Local Units encoding process")
        
        try:
            # Load preprocessed data
            data = self._load_preprocessed_data()
            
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
            
            self.logger.info(f"Local units encoding completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in local units encoding: {e}")
            raise


def main():
    """Main function to run local units encoding."""
    encoder = LocalUnitsEncoder()
    file_path = encoder.run_encoding()
    
    if file_path:
        print("\\nLocal Units Encoding Completed!")
        print(f"Encoded data saved to: {os.path.basename(file_path)}")
    else:
        print("\\nEncoding failed or no data to process.")


if __name__ == "__main__":
    main()