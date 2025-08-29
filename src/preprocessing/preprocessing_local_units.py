import os
import json
import glob
from datetime import datetime
from typing import Dict, Any, List, Optional

from src.common.utils import save_json, setup_logging, ensure_directory, load_json


class LocalUnitsPreprocessor:
    """Preprocessor for IFRC public local units data, focusing on Health Care facilities (type=2)."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('preprocessing')
        
        # Data paths
        self.raw_data_path = os.path.join(self.project_root, "data", "raw")
        self.interim_data_path = os.path.join(self.project_root, "data", "interim", "preprocessing_local_units")
        
        # Ensure output directory exists
        ensure_directory(self.interim_data_path)
        
        # Load country name to ISO3 mapping
        self.country_to_iso3 = self._load_country_to_iso3_mapping()
        
        # Health facility type mapping (health_facility_type under type=2)
        self.health_facility_types = {
            1: "Ambulance Station",
            2: "Blood Center", 
            3: "Hospital",
            4: "Pharmacy",
            5: "Primary Health Care Center",
            6: "Residential Facility",
            7: "Training Facility",
            8: "Specialized Services",
            9: "Other"
        }
    
    def _load_country_to_iso3_mapping(self) -> Dict[str, str]:
        """Load country name to ISO3 code mapping from countries file."""
        try:
            countries_files = glob.glob(os.path.join(self.raw_data_path, "countries", "raw_countries_*.json"))
            if not countries_files:
                self.logger.warning("No countries file found")
                return {}
            
            # Load the most recent countries file
            countries_file = max(countries_files, key=os.path.getmtime)
            countries_data = load_json(countries_file)
            
            country_to_iso3 = {}
            for country in countries_data.get('countries', []):
                country_name = country.get('name')
                iso3 = country.get('iso3')
                if country_name and iso3:
                    country_to_iso3[country_name] = iso3
            
            self.logger.info(f"Loaded {len(country_to_iso3)} country to ISO3 mappings")
            return country_to_iso3
            
        except Exception as e:
            self.logger.error(f"Error loading country to ISO3 mapping: {e}")
            return {}
    
    def _generate_local_unit_id(self, country: str, coordinates: Optional[List[float]], facility_type_id: int) -> str:
        """Generate stable local_unit_id using format: <ISO3>_<lat>x_<lon>x_<facilityTypeCode>"""
        # Get ISO3 code for country
        iso3 = self.country_to_iso3.get(country, 'UNK')
        
        # Handle coordinates
        if coordinates and len(coordinates) >= 2:
            lon, lat = coordinates[0], coordinates[1]
            # Round to 4 decimal places for stability
            lat_str = f"{lat:.4f}"
            lon_str = f"{lon:.4f}"
        else:
            lat_str = "0.0000"
            lon_str = "0.0000"
        
        # Use facility type ID as facility type code
        facility_code = facility_type_id
        
        # Generate local_unit_id
        local_unit_id = f"{iso3}_{lat_str}x_{lon_str}x_{facility_code}"
        
        return local_unit_id
    
    def _load_all_public_local_units(self) -> List[Dict[str, Any]]:
        """Load all public local units data from chunk files."""
        all_units = []
        
        # Find all chunk files
        chunk_files = glob.glob(os.path.join(self.raw_data_path, "public_local_units", "raw_public_local_units_chunk_*.json"))
        
        if not chunk_files:
            self.logger.warning("No public local units chunk files found")
            return []
        
        # Sort files by chunk number
        chunk_files.sort()
        
        for chunk_file in chunk_files:
            try:
                chunk_data = load_json(chunk_file)
                units = chunk_data.get('public_local_units', [])
                all_units.extend(units)
                self.logger.info(f"Loaded {len(units)} units from {os.path.basename(chunk_file)}")
                
            except Exception as e:
                self.logger.error(f"Error loading chunk file {chunk_file}: {e}")
                continue
        
        self.logger.info(f"Total public local units loaded: {len(all_units)}")
        return all_units
    
    def _filter_health_care_units(self, units: List[Dict[str, Any]]) -> List[Dict[str, Any]]:
        """Filter units to only include Health Care type (type_details.name='Health Care') and validated=True."""
        health_care_units = []
        
        for unit in units:
            # Check if type_details.name is "Health Care"
            type_details = unit.get('type_details', {})
            type_name = type_details.get('name') if isinstance(type_details, dict) else None
            
            # Check if validated is True
            validated = unit.get('validated', False)
            
            if type_name == 'Health Care' and validated == True:
                health_care_units.append(unit)
        
        self.logger.info(f"Filtered to {len(health_care_units)} Health Care units (validated=True) out of {len(units)} total units")
        return health_care_units
    
    def _extract_names_list(self, field_data: List[Dict[str, Any]]) -> List[str]:
        """Extract list of names from a field containing list of objects with name property."""
        names = []
        if isinstance(field_data, list):
            for item in field_data:
                if isinstance(item, dict) and 'name' in item:
                    names.append(item['name'])
        return names
    
    def _extract_general_fields(self, unit: Dict[str, Any]) -> Dict[str, Any]:
        """Extract general fields common to all health facility types."""
        general_fields = {}
        
        # Country information (from country_details.name) - needed for local_unit_id
        country_details = unit.get('country_details', {})
        country = country_details.get('name', 'Unknown') if isinstance(country_details, dict) else 'Unknown'
        
        # Location coordinates (from location_geojson.coordinates) - needed for local_unit_id
        location_geojson = unit.get('location_geojson', {})
        coordinates = None
        if isinstance(location_geojson, dict) and location_geojson.get('coordinates'):
            coordinates = location_geojson.get('coordinates')
        else:
            coordinates = None
        
        # Get health facility type ID for local_unit_id generation
        health = unit.get('health', {})
        health_facility_type_details = health.get('health_facility_type_details', {})
        if isinstance(health_facility_type_details, dict):
            facility_type_id = health_facility_type_details.get('id', 9)  # Default to 'Other'
        else:
            facility_type_id = health_facility_type_details if health_facility_type_details else 9
        
        # Generate stable local_unit_id (first field)
        general_fields['local_unit_id'] = self._generate_local_unit_id(country, coordinates, facility_type_id)
        
        # Basic information
        general_fields['local_branch_name'] = unit.get('local_branch_name', '')
        
        # Type information (from type_details.name)
        type_details = unit.get('type_details', {})
        general_fields['type'] = type_details.get('name', 'Unknown') if isinstance(type_details, dict) else 'Unknown'
        
        # Health facility type (from health.health_facility_type_details.name)
        general_fields['health_facility_type'] = health_facility_type_details.get('name', 'Unknown') if isinstance(health_facility_type_details, dict) else 'Unknown'
        
        # Functionality (from health.functionality_details.name)
        functionality_details = health.get('functionality_details', {})
        general_fields['functionality_details'] = functionality_details.get('name', 'Unknown') if isinstance(functionality_details, dict) else 'Unknown'
        
        # Validation status
        general_fields['validated'] = unit.get('validated', False)
        
        # Address location
        general_fields['address_loc'] = unit.get('address_loc', '')
        
        # Country and location fields (after address_loc)
        general_fields['country'] = country
        general_fields['location'] = coordinates
        
        # Operational flags (from health nested structure)
        general_fields['is_warehousing'] = health.get('is_warehousing', False)
        general_fields['is_cold_chain'] = health.get('is_cold_chain', False)
        
        # Human resources (from health nested structure)
        general_fields['total_number_of_human_resource'] = health.get('total_number_of_human_resource')
        general_fields['general_practitioner'] = health.get('general_practitioner')
        general_fields['specialist'] = health.get('specialist')
        general_fields['residents_doctor'] = health.get('residents_doctor')
        general_fields['nurse'] = health.get('nurse')
        general_fields['dentist'] = health.get('dentist')
        general_fields['nursing_aid'] = health.get('nursing_aid')
        general_fields['midwife'] = health.get('midwife')
        
        # Medical services details (extract names lists from health nested structure)
        general_fields['general_medical_services_details'] = self._extract_names_list(health.get('general_medical_services_details', []))
        general_fields['specialized_medical_beyond_primary_level_details'] = self._extract_names_list(health.get('specialized_medical_beyond_primary_level_details', []))
        general_fields['blood_services_details'] = self._extract_names_list(health.get('blood_services_details', []))
        
        # Hospital type (from health.hospital_type_details.name) - preserve null values
        hospital_type_details = health.get('hospital_type_details')
        if hospital_type_details is None:
            general_fields['hospital_type_details'] = None
        elif isinstance(hospital_type_details, dict):
            general_fields['hospital_type_details'] = hospital_type_details.get('name', 'Unknown')
        else:
            general_fields['hospital_type_details'] = 'Unknown'
        
        # Primary health care center details (extract names list from health nested structure)
        general_fields['primary_health_care_center_details'] = self._extract_names_list(health.get('primary_health_care_center_details', []))
        
        return general_fields
    
    def _extract_type_specific_fields(self, unit: Dict[str, Any], health_facility_type_id: int) -> Dict[str, Any]:
        """Extract type-specific fields based on health facility type."""
        type_specific = {}
        
        if health_facility_type_id == 1:  # Ambulance Station
            # Ambulance types are stored in the health nested structure
            health = unit.get('health', {})
            type_specific.update({
                'ambulance_type_a': health.get('ambulance_type_a'),
                'ambulance_type_b': health.get('ambulance_type_b'), 
                'ambulance_type_c': health.get('ambulance_type_c')
            })
            
        elif health_facility_type_id == 2:  # Blood Center
            # Capacity fields are stored in the health nested structure
            health = unit.get('health', {})
            type_specific.update({
                'is_in_patient_capacity': health.get('is_in_patient_capacity', False),
                'is_isolation_rooms_wards': health.get('is_isolation_rooms_wards', False),
                'maximum_capacity': health.get('maximum_capacity'),
                'number_of_isolation_rooms': health.get('number_of_isolation_rooms')
            })
            
        elif health_facility_type_id == 3:  # Hospital
            # All fields are stored in the health nested structure
            health = unit.get('health', {})
            type_specific.update({
                'is_in_patient_capacity': health.get('is_in_patient_capacity', False),
                'is_isolation_rooms_wards': health.get('is_isolation_rooms_wards', False),
                'maximum_capacity': health.get('maximum_capacity'),
                'number_of_isolation_rooms': health.get('number_of_isolation_rooms'),
                'is_teaching_hospital': health.get('is_teaching_hospital', False)
            })
            
        elif health_facility_type_id == 4:  # Pharmacy
            # All fields are stored in the health nested structure
            health = unit.get('health', {})
            type_specific.update({
                'is_in_patient_capacity': health.get('is_in_patient_capacity', False),
                'is_isolation_rooms_wards': health.get('is_isolation_rooms_wards', False),
                'maximum_capacity': health.get('maximum_capacity'),
                'number_of_isolation_rooms': health.get('number_of_isolation_rooms')
            })
            
        elif health_facility_type_id in [5, 6]:  # Primary Health Care Center & Residential Facility
            # All fields are stored in the health nested structure
            health = unit.get('health', {})
            type_specific.update({
                'is_in_patient_capacity': health.get('is_in_patient_capacity', False),
                'is_isolation_rooms_wards': health.get('is_isolation_rooms_wards', False),
                'maximum_capacity': health.get('maximum_capacity'),
                'number_of_isolation_rooms': health.get('number_of_isolation_rooms')
            })
            
        elif health_facility_type_id == 7:  # Training Facility
            # All fields are stored in the health nested structure
            health = unit.get('health', {})
            # Professional training facilities details (extract names list)
            type_specific['professional_training_facilities_details'] = self._extract_names_list(health.get('professional_training_facilities_details', []))
            
            type_specific.update({
                'is_in_patient_capacity': health.get('is_in_patient_capacity', False),
                'is_isolation_rooms_wards': health.get('is_isolation_rooms_wards', False),
                'maximum_capacity': health.get('maximum_capacity'),
                'number_of_isolation_rooms': health.get('number_of_isolation_rooms')
            })
            
        elif health_facility_type_id in [8, 9]:  # Specialized Services & Other
            # All fields are stored in the health nested structure
            health = unit.get('health', {})
            type_specific.update({
                'is_teaching_hospital': health.get('is_teaching_hospital', False),
                'is_in_patient_capacity': health.get('is_in_patient_capacity', False),
                'is_isolation_rooms_wards': health.get('is_isolation_rooms_wards', False),
                'maximum_capacity': health.get('maximum_capacity'),
                'number_of_isolation_rooms': health.get('number_of_isolation_rooms')
            })
        
        return type_specific
    
    def process_health_care_units(self) -> Dict[int, List[Dict[str, Any]]]:
        """Process all health care units and organize by facility type."""
        # Load all public local units
        all_units = self._load_all_public_local_units()
        
        if not all_units:
            self.logger.warning("No public local units data found")
            return {}
        
        # Filter to health care units only (type=2)
        health_care_units = self._filter_health_care_units(all_units)
        
        if not health_care_units:
            self.logger.warning("No health care units found")
            return {}
        
        # Group by health facility type
        units_by_type = {}
        
        for unit in health_care_units:
            # Get health facility type from nested health structure
            health = unit.get('health', {})
            health_facility_type_details = health.get('health_facility_type_details', {})
            
            # Extract health facility type ID
            if isinstance(health_facility_type_details, dict):
                health_facility_type_id = health_facility_type_details.get('id')
            else:
                health_facility_type_id = health_facility_type_details
            
            if health_facility_type_id not in self.health_facility_types:
                self.logger.warning(f"Unknown health facility type ID: {health_facility_type_id}")
                continue
            
            if health_facility_type_id not in units_by_type:
                units_by_type[health_facility_type_id] = []
            
            # Extract general fields
            general_fields = self._extract_general_fields(unit)
            
            # Extract type-specific fields
            type_specific_fields = self._extract_type_specific_fields(unit, health_facility_type_id)
            
            # Combine all fields
            processed_unit = {
                **general_fields,
                **type_specific_fields
            }
            
            units_by_type[health_facility_type_id].append(processed_unit)
        
        # Log statistics
        total_processed = sum(len(units) for units in units_by_type.values())
        self.logger.info(f"Processed {total_processed} health care units across {len(units_by_type)} facility types")
        
        for facility_type_id, units in units_by_type.items():
            facility_name = self.health_facility_types[facility_type_id]
            self.logger.info(f"  {facility_name}: {len(units)} units")
        
        return units_by_type
    
    def save_processed_data(self, units_by_type: Dict[int, List[Dict[str, Any]]]) -> List[str]:
        """Save processed data to separate JSON files by facility type."""
        saved_files = []
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        for facility_type_id, units in units_by_type.items():
            facility_name = self.health_facility_types[facility_type_id].lower().replace(' ', '_')
            filename = f"preprocessing_local_units_{facility_name}_{timestamp}.json"
            file_path = os.path.join(self.interim_data_path, filename)
            
            # Create data structure
            processed_data = {
                'metadata': {
                    'processing_date': datetime.now().isoformat(),
                    'facility_type_id': facility_type_id,
                    'facility_type_name': self.health_facility_types[facility_type_id],
                    'total_units': len(units),
                    'data_type': 'preprocessed_health_care_units'
                },
                'health_care_units': units
            }
            
            save_json(processed_data, file_path)
            saved_files.append(file_path)
            self.logger.info(f"Saved {len(units)} {self.health_facility_types[facility_type_id]} units to: {filename}")
        
        # Create summary index file
        index_filename = f"preprocessing_local_units_index_{timestamp}.json"
        index_file_path = os.path.join(self.interim_data_path, index_filename)
        
        index_data = {
            'metadata': {
                'processing_date': datetime.now().isoformat(),
                'total_facility_types': len(units_by_type),
                'total_units': sum(len(units) for units in units_by_type.values()),
                'data_type': 'preprocessed_health_care_units_index'
            },
            'facility_types': [
                {
                    'facility_type_id': facility_type_id,
                    'facility_type_name': self.health_facility_types[facility_type_id],
                    'unit_count': len(units),
                    'file_name': os.path.basename(saved_files[i])
                }
                for i, (facility_type_id, units) in enumerate(units_by_type.items())
            ]
        }
        
        save_json(index_data, index_file_path)
        saved_files.append(index_file_path)
        self.logger.info(f"Created index file: {os.path.basename(index_file_path)}")
        
        return saved_files
    
    def run_preprocessing(self) -> List[str]:
        """Run the complete local units preprocessing process."""
        self.logger.info("Starting IFRC Health Care Units preprocessing")
        
        try:
            # Process health care units
            units_by_type = self.process_health_care_units()
            
            if not units_by_type:
                self.logger.warning("No health care units to process")
                return []
            
            # Save processed data
            saved_files = self.save_processed_data(units_by_type)
            
            self.logger.info(f"Health care units preprocessing completed successfully")
            return saved_files
            
        except Exception as e:
            self.logger.error(f"Error in health care units preprocessing: {e}")
            raise


def main():
    """Main function to run local units preprocessing."""
    preprocessor = LocalUnitsPreprocessor()
    saved_files = preprocessor.run_preprocessing()
    
    print("\\nHealth Care Units Preprocessing Completed!")
    print(f"Created {len(saved_files)} files:")
    for file_path in saved_files:
        print(f"  - {os.path.basename(file_path)}")


if __name__ == "__main__":
    main()