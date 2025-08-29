import os
import glob
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Any, Optional

from src.common.utils import setup_logging, ensure_directory, load_json


class UnitFeaturesExtractor:
    """Extract features from local units data for analysis."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('unit_features_extractor')
        
        # Data paths
        self.processed_data_path = os.path.join(self.project_root, "data", "processed", "processed_local_units")
        self.features_data_path = os.path.join(self.project_root, "data", "features")
        self.output_path = os.path.join(self.features_data_path, "unit_features")
        self.district_index_path = os.path.join(self.features_data_path, "district_index")
        
        # Ensure output directory exists
        ensure_directory(self.output_path)
    
    def _find_latest_file(self, pattern: str, directory: str) -> Optional[str]:
        """Find the most recent file matching the pattern."""
        files = glob.glob(os.path.join(directory, pattern))
        if not files:
            return None
        return max(files, key=os.path.getmtime)
    
    def load_input_data(self) -> tuple:
        """Load the required data files."""
        self.logger.info("Loading input data files...")
        
        # Load processed_local_units
        units_pattern = "processed_local_units_*.csv"
        units_file = self._find_latest_file(units_pattern, self.processed_data_path)
        if not units_file:
            raise FileNotFoundError(f"No file matching {units_pattern} found in {self.processed_data_path}")
        
        # Load district_spatial_index for ISO3 mapping
        district_pattern = "district_spatial_index_*.csv"
        district_file = self._find_latest_file(district_pattern, self.district_index_path)
        if not district_file:
            raise FileNotFoundError(f"No file matching {district_pattern} found in {self.district_index_path}")
        
        self.logger.info(f"Loading local units: {os.path.basename(units_file)}")
        units_df = pd.read_csv(units_file)
        
        self.logger.info(f"Loading districts: {os.path.basename(district_file)}")
        districts_df = pd.read_csv(district_file)
        
        self.logger.info(f"Loaded {len(units_df)} local units")
        self.logger.info(f"Loaded {len(districts_df)} districts")
        
        return units_df, districts_df
    
    def extract_main_health_facility_type(self, row: pd.Series) -> Optional[int]:
        """Extract main health facility type from one-hot encoded columns."""
        health_facility_types = [
            'health_facility_type_1', 'health_facility_type_2', 'health_facility_type_3',
            'health_facility_type_4', 'health_facility_type_5', 'health_facility_type_6',
            'health_facility_type_7', 'health_facility_type_8', 'health_facility_type_9'
        ]
        
        for col in health_facility_types:
            if col in row and row[col] == 1:
                # Extract the type ID from column name
                type_id = int(col.split('_')[-1])
                return type_id
        return None
    
    def extract_functionality(self, row: pd.Series) -> Optional[int]:
        """Extract main functionality from one-hot encoded columns."""
        functionality_types = [
            'functionality_1', 'functionality_2', 'functionality_3', 'functionality_4'
        ]
        
        for col in functionality_types:
            if col in row and row[col] == 1:
                # Extract the functionality ID from column name
                func_id = int(col.split('_')[-1])
                return func_id
        return None
    
    def extract_functionality_score(self, row: pd.Series) -> Optional[float]:
        """Extract functionality score based on functionality type."""
        functionality_types = [
            'functionality_1', 'functionality_2', 'functionality_3', 'functionality_4'
        ]
        
        # Check which functionality is active
        for col in functionality_types:
            if col in row and row[col] == 1:
                func_id = int(col.split('_')[-1])
                # Map functionality IDs to scores
                # You might need to adjust these mappings based on your data dictionary
                if func_id == 1:  # Assuming 1 = fully functional
                    return 1.0
                elif func_id == 2:  # Assuming 2 = partially functional
                    return 0.5
                elif func_id == 3:  # Assuming 3 = not functional
                    return 0.0
                elif func_id == 4:  # Assuming 4 = no information
                    return None
        return None
    
    def extract_functionality_operational(self, row: pd.Series) -> Optional[int]:
        """Extract functionality operational status (1 if fully/partially functional, 0 otherwise)."""
        functionality_types = [
            'functionality_1', 'functionality_2', 'functionality_3', 'functionality_4'
        ]
        
        # Check which functionality is active
        for col in functionality_types:
            if col in row and row[col] == 1:
                func_id = int(col.split('_')[-1])
                # Map functionality IDs to operational status
                if func_id in [1, 2]:  # Assuming 1=fully, 2=partially functional
                    return 1
                else:  # Not functional or no information
                    return 0
        return 0
    
    def get_iso3_from_unit_id(self, local_unit_id: str) -> Optional[str]:
        """Get ISO3 country code directly from local_unit_id prefix."""
        if pd.isna(local_unit_id) or not local_unit_id:
            return None
        
        # Extract prefix from local_unit_id (assuming format: PREFIX_rest_of_id)
        if '_' in local_unit_id:
            country_prefix = local_unit_id.split('_')[0].upper()
            # The prefix is typically already the ISO3 code
            return country_prefix
        
        return None
    
    def safe_log_transform(self, value: Any) -> Optional[float]:
        """Safely apply log1p transformation to numerical values."""
        if pd.isna(value) or value is None:
            return None
        try:
            num_val = float(value)
            if num_val <= 0:
                return None
            return np.log1p(num_val)  # log(1 + x)
        except:
            return None
    
    def is_missing_indicator(self, value: Any) -> int:
        """Create missing indicator (1 if missing/0/null, 0 if has value)."""
        if pd.isna(value) or value is None or value == 0:
            return 1
        return 0
    
    def count_services(self, row: pd.Series, service_prefix: str) -> int:
        """Count the number of services of a specific type."""
        count = 0
        for col in row.index:
            if col.startswith(service_prefix) and row[col] == 1:
                count += 1
        return count
    
    def create_unit_features(self, units_df: pd.DataFrame, districts_df: pd.DataFrame) -> pd.DataFrame:
        """Create comprehensive unit features dataset."""
        self.logger.info("Creating unit features dataset...")
        
        features_list = []
        
        for idx, row in units_df.iterrows():
            features = {}
            
            # Basic information
            local_unit_id = row.get('local_unit_id')
            features['Local_unit_id'] = local_unit_id
            features['Main_health_facility_type'] = self.extract_main_health_facility_type(row)
            features['functionality'] = self.extract_functionality(row)
            
            # Functionality scoring
            features['functionality_score'] = self.extract_functionality_score(row)
            features['functionality_operational'] = self.extract_functionality_operational(row)
            
            # ISO3 from local_unit_id prefix
            features['Iso3'] = self.get_iso3_from_unit_id(local_unit_id)
            
            # Coordinates
            lon = row.get('lon')
            lat = row.get('lat')
            
            # Unit country frequency
            features['Unit_country_frequency'] = row.get('unit_country_frequency', 0)
            
            # Has coordinates check
            features['Has_coords'] = 1 if (pd.notna(lon) and pd.notna(lat) and lon != 0 and lat != 0) else 0
            
            # Coordinates
            features['Unit_lon'] = lon if pd.notna(lon) else None
            features['Unit_lat'] = lat if pd.notna(lat) else None
            
            # Human resources with log transformation
            hr_fields = [
                'total_number_of_human_resource', 'general_practitioner', 'specialist',
                'residents_doctor', 'nurse', 'dentist', 'nursing_aid', 'midwife'
            ]
            
            for field in hr_fields:
                value = row.get(field, 0)
                features[f'Log1p_{field}'] = self.safe_log_transform(value)
                features[f'is_{field}_missing'] = self.is_missing_indicator(value)
            
            # Calculate ambulance total and missing indicator
            ambulance_a = row.get('ambulance_type_a', 0) or 0
            ambulance_b = row.get('ambulance_type_b', 0) or 0 
            ambulance_c = row.get('ambulance_type_c', 0) or 0
            ambulance_total = ambulance_a + ambulance_b + ambulance_c
            
            features['Log1p_ambulance_total'] = self.safe_log_transform(ambulance_total)
            features['is_ambulancing_missing'] = 1 if ambulance_total == 0 else 0
            
            # Ambulance counts with log transformation
            ambulance_fields = ['ambulance_type_a', 'ambulance_type_b', 'ambulance_type_c']
            for field in ambulance_fields:
                value = row.get(field, 0)
                features[f'Log1p_{field}'] = self.safe_log_transform(value)
                features[f'is_{field}_missing'] = self.is_missing_indicator(value)
            
            # Capacity fields with log transformation
            capacity_fields = ['maximum_capacity', 'number_of_isolation_rooms']
            for field in capacity_fields:
                value = row.get(field, 0)
                features[f'Log1p_{field}'] = self.safe_log_transform(value)
                features[f'is_{field}_missing'] = self.is_missing_indicator(value)
            
            # Binary facility features
            binary_fields = [
                'is_warehousing', 'is_cold_chain', 'is_in_patient_capacity',
                'is_isolation_rooms', 'is_teaching_hospital'
            ]
            for field in binary_fields:
                # Handle different column names that might exist
                actual_field = field
                if field == 'is_isolation_rooms' and 'is_isolation_rooms_wards' in row.index:
                    actual_field = 'is_isolation_rooms_wards'
                
                features[field] = row.get(actual_field, 0)
            
            # Count different types of services
            features['Log1p_count_general_medical_services'] = self.safe_log_transform(
                self.count_services(row, 'general_medical_services_')
            )
            features['is_count_general_medical_services_missing'] = self.is_missing_indicator(
                self.count_services(row, 'general_medical_services_')
            )
            
            features['Log1p_count_specialized_medical_beyond_primary_level'] = self.safe_log_transform(
                self.count_services(row, 'specialized_medical_beyond_primary_level_')
            )
            features['is_count_specialized_medical_beyond_primary_level_missing'] = self.is_missing_indicator(
                self.count_services(row, 'specialized_medical_beyond_primary_level_')
            )
            
            features['Log1p_count_blood_services'] = self.safe_log_transform(
                self.count_services(row, 'blood_services_')
            )
            features['is_count_blood_services_missing'] = self.is_missing_indicator(
                self.count_services(row, 'blood_services_')
            )
            
            features['Log1p_count_hospital_type'] = self.safe_log_transform(
                self.count_services(row, 'hospital_type_')
            )
            features['is_count_hospital_type_missing'] = self.is_missing_indicator(
                self.count_services(row, 'hospital_type_')
            )
            
            features['Log1p_count_primary_health_care_center'] = self.safe_log_transform(
                self.count_services(row, 'primary_health_care_center_')
            )
            features['is_count_primary_health_care_center_missing'] = self.is_missing_indicator(
                self.count_services(row, 'primary_health_care_center_')
            )
            
            features['Log1p_count_professional_training_facilities'] = self.safe_log_transform(
                self.count_services(row, 'professional_training_facilities_')
            )
            features['is_count_professional_training_facilities_missing'] = self.is_missing_indicator(
                self.count_services(row, 'professional_training_facilities_')
            )
            
            features_list.append(features)
        
        features_df = pd.DataFrame(features_list)
        self.logger.info(f"Created features for {len(features_df)} units")
        
        return features_df
    
    def save_features_data(self, features_df: pd.DataFrame) -> str:
        """Save the features dataset to CSV file."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        filename = f"unit_features_{timestamp}.csv"
        file_path = os.path.join(self.output_path, filename)
        features_df.to_csv(file_path, index=False, encoding='utf-8')
        
        self.logger.info(f"Saved unit features: {filename}")
        self.logger.info(f"File size: {os.path.getsize(file_path)} bytes")
        self.logger.info(f"Total units: {len(features_df)}")
        
        # Log sample of features
        if not features_df.empty:
            self.logger.info("Sample of unit features:")
            sample_cols = ['Local_unit_id', 'Main_health_facility_type', 'functionality', 
                          'Iso3', 'Unit_country_frequency', 'Has_coords']
            available_cols = [col for col in sample_cols if col in features_df.columns]
            if available_cols:
                self.logger.info(f"First row: {dict(features_df[available_cols].iloc[0])}")
        
        # Log statistics
        units_with_coords = (features_df['Has_coords'] == 1).sum()
        self.logger.info(f"Units with coordinates: {units_with_coords}/{len(features_df)}")
        
        return file_path
    
    def extract_unit_features(self) -> str:
        """Main method to extract unit features."""
        self.logger.info("Starting unit features extraction...")
        
        try:
            # Load input data
            units_df, districts_df = self.load_input_data()
            
            # Create features
            features_df = self.create_unit_features(units_df, districts_df)
            
            # Save results
            file_path = self.save_features_data(features_df)
            
            self.logger.info("Unit features extraction completed successfully!")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in unit features extraction: {e}")
            raise


def main():
    """Main function to run unit features extraction."""
    extractor = UnitFeaturesExtractor()
    
    try:
        file_path = extractor.extract_unit_features()
        
        print("\nUnit Features Extraction Completed!")
        print(f"Features saved to: {os.path.basename(file_path)}")
        
    except Exception as e:
        print(f"\nUnit features extraction failed: {e}")


if __name__ == "__main__":
    main()