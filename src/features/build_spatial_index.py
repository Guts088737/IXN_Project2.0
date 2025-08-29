import os
import json
import glob
import pandas as pd
from datetime import datetime
from typing import Dict, Any, List, Optional

from src.common.utils import load_json, setup_logging, ensure_directory


class SpatialIndexBuilder:
    """Builder for spatial index from districts data."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('features')
        
        # Data paths
        self.raw_data_path = os.path.join(self.project_root, "data", "raw")
        self.features_data_path = os.path.join(self.project_root, "data", "features", "district_index")
        
        # Ensure output directory exists
        ensure_directory(self.features_data_path)
    
    def _load_districts_data(self) -> List[Dict[str, Any]]:
        """Load districts data from raw data files."""
        try:
            districts_files = glob.glob(os.path.join(self.raw_data_path, "districts", "raw_districts_*.json"))
            if not districts_files:
                self.logger.warning("No districts file found")
                return []
            
            # Load the most recent districts file
            districts_file = max(districts_files, key=os.path.getmtime)
            self.logger.info(f"Loading districts from: {os.path.basename(districts_file)}")
            
            districts_data = load_json(districts_file)
            districts_list = districts_data.get('districts', [])
            
            self.logger.info(f"Loaded {len(districts_list)} districts")
            return districts_list
            
        except Exception as e:
            self.logger.error(f"Error loading districts data: {e}")
            return []
    
    def _extract_bbox_from_coordinates(self, coordinates) -> tuple:
        """
        Extract bounding box (min_lon, max_lon, min_lat, max_lat) from geometry coordinates.
        
        Args:
            coordinates: Nested coordinate arrays
            
        Returns:
            Tuple of (min_lon, max_lon, min_lat, max_lat) or (None, None, None, None)
        """
        if not coordinates:
            return None, None, None, None
        
        try:
            # Flatten all coordinate pairs
            all_coords = []
            
            def extract_coords(coord_structure):
                """Recursively extract coordinate pairs from nested structure."""
                if isinstance(coord_structure, list):
                    if (len(coord_structure) == 2 and 
                        isinstance(coord_structure[0], (int, float)) and 
                        isinstance(coord_structure[1], (int, float))):
                        # This is a coordinate pair [lon, lat]
                        all_coords.append(coord_structure)
                    else:
                        # This is a nested structure, recurse
                        for item in coord_structure:
                            extract_coords(item)
            
            extract_coords(coordinates)
            
            if not all_coords:
                return None, None, None, None
            
            # Extract min/max values
            lons = [coord[0] for coord in all_coords]
            lats = [coord[1] for coord in all_coords]
            
            min_lon = min(lons)
            max_lon = max(lons)
            min_lat = min(lats)
            max_lat = max(lats)
            
            return min_lon, max_lon, min_lat, max_lat
            
        except (KeyError, IndexError, TypeError) as e:
            self.logger.warning(f"Failed to extract bbox from coordinates: {e}")
            return None, None, None, None

    def _process_district(self, district: Dict[str, Any]) -> Optional[Dict[str, Any]]:
        """Process a single district and extract required fields."""
        try:
            # Skip deprecated districts
            is_deprecated = district.get('is_deprecated', False)
            if is_deprecated:
                return None
            
            # Extract basic fields
            district_id = district.get('id')
            district_code = district.get('code')
            district_name = district.get('name')
            country_iso2 = district.get('country_iso')
            country_iso3 = district.get('country_iso3')
            country_name = district.get('country_name')
            
            # Extract centroid coordinates
            centroid = district.get('centroid', {})
            centroid_coordinates = centroid.get('coordinates', [])
            
            centroid_lon = None
            centroid_lat = None
            if isinstance(centroid_coordinates, list) and len(centroid_coordinates) >= 2:
                centroid_lon = centroid_coordinates[0]
                centroid_lat = centroid_coordinates[1]
            
            # Extract bbox for geometry field - split into separate columns
            bbox = district.get('bbox', {})
            geometry_type = None
            geometry_coordinates = None
            min_lon = None
            max_lon = None
            min_lat = None
            max_lat = None
            
            if bbox:
                geometry_type = bbox.get('type')
                coordinates = bbox.get('coordinates')
                if coordinates:
                    geometry_coordinates = json.dumps(coordinates)  # Store coordinates as JSON string
                    # Extract bounding box coordinates
                    min_lon, max_lon, min_lat, max_lat = self._extract_bbox_from_coordinates(coordinates)
            
            # Build processed district
            processed_district = {
                'District_id': district_id,
                'District_code': district_code,
                'District_name': district_name,
                'country_iso2': country_iso2,
                'Country_iso3': country_iso3,
                'Country_name': country_name,
                'Is_deprecated': is_deprecated,
                'Centroid_lon': centroid_lon,
                'Centroild_lat': centroid_lat,  # Note: keeping the typo as requested
                'geometry_type': geometry_type,
                'geometry_coordinates': geometry_coordinates,
                'min_lon': min_lon,
                'max_lon': max_lon,
                'min_lat': min_lat,
                'max_lat': max_lat
            }
            
            return processed_district
            
        except Exception as e:
            self.logger.error(f"Error processing district {district.get('id', 'unknown')}: {e}")
            return None
    
    def process_districts(self) -> List[Dict[str, Any]]:
        """Process all districts data."""
        self.logger.info("Starting districts processing for spatial index")
        
        # Load districts data
        districts = self._load_districts_data()
        
        if not districts:
            self.logger.warning("No districts data to process")
            return []
        
        # Process each district
        processed_districts = []
        deprecated_count = 0
        
        for district in districts:
            processed_district = self._process_district(district)
            
            if processed_district is not None:
                processed_districts.append(processed_district)
            else:
                deprecated_count += 1
        
        self.logger.info(f"Processed {len(processed_districts)} active districts")
        self.logger.info(f"Filtered out {deprecated_count} deprecated districts")
        
        return processed_districts
    
    def _check_and_clean_data(self, df: pd.DataFrame) -> pd.DataFrame:
        """
        Check uniqueness and clean district_code and district_id.
        
        Args:
            df: DataFrame to clean
            
        Returns:
            Cleaned DataFrame
        """
        initial_count = len(df)
        self.logger.info(f"Initial record count: {initial_count}")
        
        # Check for null values
        null_district_id = df['District_id'].isna().sum()
        null_district_code = df['District_code'].isna().sum()
        
        self.logger.info(f"Null District_id count: {null_district_id}")
        self.logger.info(f"Null District_code count: {null_district_code}")
        
        # Remove rows with null district_id or district_code
        df_clean = df.dropna(subset=['District_id', 'District_code']).copy()
        
        removed_null_count = initial_count - len(df_clean)
        if removed_null_count > 0:
            self.logger.info(f"Removed {removed_null_count} rows with null District_id or District_code")
        
        # Check for duplicates before removal
        duplicate_ids = df_clean.duplicated(subset=['District_id']).sum()
        duplicate_codes = df_clean.duplicated(subset=['District_code']).sum()
        duplicate_both = df_clean.duplicated(subset=['District_id', 'District_code']).sum()
        
        self.logger.info(f"Duplicate District_id count: {duplicate_ids}")
        self.logger.info(f"Duplicate District_code count: {duplicate_codes}")
        self.logger.info(f"Duplicate both District_id and District_code: {duplicate_both}")
        
        if duplicate_ids > 0:
            self.logger.warning("Found duplicate District_id values:")
            duplicate_id_values = df_clean[df_clean.duplicated(subset=['District_id'], keep=False)]['District_id'].unique()
            for dup_id in duplicate_id_values[:5]:  # Show first 5
                count = df_clean[df_clean['District_id'] == dup_id].shape[0]
                self.logger.warning(f"  District_id {dup_id}: {count} occurrences")
        
        if duplicate_codes > 0:
            self.logger.warning("Found duplicate District_code values:")
            duplicate_code_values = df_clean[df_clean.duplicated(subset=['District_code'], keep=False)]['District_code'].unique()
            for dup_code in duplicate_code_values[:5]:  # Show first 5
                count = df_clean[df_clean['District_code'] == dup_code].shape[0]
                self.logger.warning(f"  District_code {dup_code}: {count} occurrences")
        
        # Remove duplicates - keep first occurrence
        df_deduped = df_clean.drop_duplicates(subset=['District_id', 'District_code'], keep='first')
        
        removed_dup_count = len(df_clean) - len(df_deduped)
        if removed_dup_count > 0:
            self.logger.info(f"Removed {removed_dup_count} duplicate rows")
        
        final_count = len(df_deduped)
        self.logger.info(f"Final record count after cleaning: {final_count}")
        
        return df_deduped

    def save_to_csv(self, processed_districts: List[Dict[str, Any]]) -> str:
        """Save processed districts to CSV file."""
        if not processed_districts:
            self.logger.warning("No data to save")
            return ""
        
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"district_spatial_index_{timestamp}.csv"
        file_path = os.path.join(self.features_data_path, filename)
        
        # Convert to DataFrame
        df = pd.DataFrame(processed_districts)
        
        # Clean data for uniqueness and null values
        self.logger.info("Performing data cleaning and deduplication...")
        df_clean = self._check_and_clean_data(df)
        
        # Save as CSV
        try:
            df_clean.to_csv(file_path, index=False, encoding='utf-8')
            self.logger.info(f"Spatial index saved to: {filename}")
            self.logger.info(f"File size: {os.path.getsize(file_path)} bytes")
            self.logger.info(f"Total districts: {len(df_clean)}")
            
            # Log some statistics
            countries_count = df_clean['Country_name'].nunique()
            self.logger.info(f"Districts across {countries_count} countries")
            
            # Count valid coordinates
            valid_coords = df_clean[['min_lon', 'max_lon', 'min_lat', 'max_lat']].notna().all(axis=1).sum()
            self.logger.info(f"Districts with valid bounding box coordinates: {valid_coords}")
            
            # Sample of data
            self.logger.info("Sample of processed data:")
            sample_cols = ['District_id', 'District_code', 'District_name', 'Country_name', 'min_lon', 'max_lon', 'min_lat', 'max_lat']
            available_cols = [col for col in sample_cols if col in df_clean.columns]
            if not df_clean.empty and available_cols:
                self.logger.info(f"First row sample: {dict(df_clean[available_cols].iloc[0])}")
            
        except Exception as e:
            self.logger.error(f"Error saving CSV file: {e}")
            raise
        
        return file_path
    
    def build_spatial_index(self) -> str:
        """Build the complete spatial index."""
        self.logger.info("Starting IFRC Districts Spatial Index building")
        
        try:
            # Process districts
            processed_districts = self.process_districts()
            
            if not processed_districts:
                self.logger.warning("No districts to process")
                return ""
            
            # Save to CSV
            file_path = self.save_to_csv(processed_districts)
            
            self.logger.info("Districts spatial index building completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in spatial index building: {e}")
            raise


def main():
    """Main function to build spatial index."""
    builder = SpatialIndexBuilder()
    file_path = builder.build_spatial_index()
    
    if file_path:
        print(f"\nSpatial Index Building Completed!")
        print(f"Spatial index saved to: {os.path.basename(file_path)}")
    else:
        print(f"\nSpatial index building failed or no data to process.")


if __name__ == "__main__":
    main()