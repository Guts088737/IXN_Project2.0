import os
import json
import glob
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
from dateutil import parser
import math

from src.common.utils import save_json, setup_logging, ensure_directory, load_json


class PredictedEventsPreprocessor:
    """Preprocessor for predicted events data, focusing on coordinate-to-district mapping."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('preprocessing')
        
        # Data paths
        self.raw_data_path = os.path.join(self.project_root, "data", "raw")
        self.interim_data_path = os.path.join(self.project_root, "data", "interim", "preprocessing_predicted_events")
        
        # Ensure output directory exists
        ensure_directory(self.interim_data_path)
        
        # Load reference data
        self.districts_data = self._load_districts_data()
        self.districts_by_country = self._load_districts_by_country()
    
    def _load_districts_data(self) -> List[Dict[str, Any]]:
        """Load districts data for coordinate-to-district mapping."""
        try:
            districts_files = glob.glob(os.path.join(self.raw_data_path, "districts", "raw_districts_*.json"))
            if not districts_files:
                self.logger.warning("No districts file found")
                return []
            
            # Load the most recent districts file
            districts_file = max(districts_files, key=os.path.getmtime)
            districts_data = load_json(districts_file)
            
            districts_list = districts_data.get('districts', [])
            self.logger.info(f"Loaded {len(districts_list)} districts for coordinate mapping")
            
            return districts_list
            
        except Exception as e:
            self.logger.error(f"Error loading districts data: {e}")
            return []
    
    def _load_districts_by_country(self) -> Dict[str, List[str]]:
        """Load districts mapping by country name for fallback mechanism."""
        try:
            districts_files = glob.glob(os.path.join(self.raw_data_path, "districts", "raw_districts_*.json"))
            if not districts_files:
                self.logger.warning("No districts file found")
                return {}
            
            # Load the most recent districts file
            districts_file = max(districts_files, key=os.path.getmtime)
            districts_data = load_json(districts_file)
            
            districts_by_country = {}
            for district in districts_data.get('districts', []):
                country_name = district.get('country_name')
                district_code = district.get('code')
                
                if country_name and district_code:
                    if country_name not in districts_by_country:
                        districts_by_country[country_name] = []
                    districts_by_country[country_name].append(district_code)
            
            # Log some statistics
            total_countries = len(districts_by_country)
            total_districts = sum(len(districts) for districts in districts_by_country.values())
            self.logger.info(f"Loaded districts for {total_countries} countries, total {total_districts} districts for fallback")
            
            return districts_by_country
            
        except Exception as e:
            self.logger.error(f"Error loading districts by country: {e}")
            return {}
    
    def _load_predicted_events(self) -> List[Dict[str, Any]]:
        """Load predicted events data."""
        try:
            predicted_events_file = os.path.join(self.raw_data_path, "predicted_events", "raw_predicted_events.json")
            if not os.path.exists(predicted_events_file):
                self.logger.warning("No predicted events file found")
                return []
            
            predicted_events_data = load_json(predicted_events_file)
            events = predicted_events_data.get('raw_predicted_events', [])
            
            self.logger.info(f"Loaded {len(events)} predicted events")
            return events
            
        except Exception as e:
            self.logger.error(f"Error loading predicted events: {e}")
            return []
    
    def _calculate_distance(self, lat1: float, lon1: float, lat2: float, lon2: float) -> float:
        """Calculate distance between two coordinates using Haversine formula."""
        # Convert coordinates to radians
        lat1, lon1, lat2, lon2 = map(math.radians, [lat1, lon1, lat2, lon2])
        
        # Haversine formula
        dlat = lat2 - lat1
        dlon = lon2 - lon1
        a = math.sin(dlat/2)**2 + math.cos(lat1) * math.cos(lat2) * math.sin(dlon/2)**2
        c = 2 * math.asin(math.sqrt(a))
        
        # Earth radius in kilometers
        r = 6371
        return c * r
    
    def _point_in_polygon(self, lat: float, lon: float, polygon_coords: List[List[float]]) -> bool:
        """Check if a point is inside a polygon using ray casting algorithm."""
        x, y = lon, lat
        n = len(polygon_coords)
        inside = False
        
        p1x, p1y = polygon_coords[0]
        for i in range(1, n + 1):
            p2x, p2y = polygon_coords[i % n]
            if y > min(p1y, p2y):
                if y <= max(p1y, p2y):
                    if x <= max(p1x, p2x):
                        if p1y != p2y:
                            xinters = (y - p1y) * (p2x - p1x) / (p2y - p1y) + p1x
                        if p1x == p2x or x <= xinters:
                            inside = not inside
            p1x, p1y = p2x, p2y
        
        return inside
    
    def _find_district_for_coordinates(self, coordinates: List[float]) -> Optional[str]:
        """Find the district code for given coordinates [longitude, latitude]."""
        if not coordinates or len(coordinates) != 2:
            return None
        
        lon, lat = coordinates[0], coordinates[1]
        
        # Validate coordinates
        if not (-180 <= lon <= 180 and -90 <= lat <= 90):
            self.logger.warning(f"Invalid coordinates: {coordinates}")
            return None
        
        best_district = None
        min_distance = float('inf')
        
        for district in self.districts_data:
            district_code = district.get('code')
            bbox = district.get('bbox')
            
            if not district_code or not bbox:
                continue
            
            # Check if point is within district bbox (polygon)
            try:
                if bbox.get('type') == 'Polygon' and bbox.get('coordinates'):
                    polygon_coords = bbox['coordinates'][0]  # First ring of polygon
                    
                    if self._point_in_polygon(lat, lon, polygon_coords):
                        # Point is inside this district
                        return district_code
                    
                    # Calculate distance to polygon center as fallback
                    center_lat = sum(coord[1] for coord in polygon_coords) / len(polygon_coords)
                    center_lon = sum(coord[0] for coord in polygon_coords) / len(polygon_coords)
                    
                    distance = self._calculate_distance(lat, lon, center_lat, center_lon)
                    if distance < min_distance:
                        min_distance = distance
                        best_district = district_code
                        
            except Exception as e:
                self.logger.debug(f"Error processing district {district_code}: {e}")
                continue
        
        # If no exact match found, return the closest district
        if best_district and min_distance < 50:  # Within 50km
            self.logger.debug(f"Using closest district {best_district} at {min_distance:.2f}km for coordinates {coordinates}")
            return best_district
        
        self.logger.warning(f"No district found for coordinates {coordinates}")
        return None
    
    def _parse_datetime(self, date_str: str) -> Optional[str]:
        """Parse datetime string and return ISO format string consistent with historical events."""
        if not date_str:
            return None
        
        try:
            # Parse the datetime string
            parsed_date = parser.parse(date_str)
            # Return in ISO format consistent with historical events
            return parsed_date.isoformat()
        except (ValueError, TypeError, parser.ParserError):
            return None
    
    def _process_predicted_event(self, event: Dict[str, Any]) -> Dict[str, Any]:
        """Process a single predicted event."""
        # Extract basic event info
        event_id = event.get('event_id')
        disaster_type = event.get('disaster_type', 'Unknown')
        region = event.get('region', 'Unknown')
        country = event.get('country', 'Unknown')
        
        # Find district based on coordinates
        coordinates = event.get('coordinates', [])
        district_code = self._find_district_for_coordinates(coordinates)
        
        # Set district-related fields with fallback mechanism
        if district_code:
            district_codes = [district_code]
            n_districts_affected = 1
            is_district_missing = 0
        else:
            # District info is missing, set flag and apply fallback mechanism
            is_district_missing = 1
            self.logger.debug(f"No district found for coordinates {coordinates}, applying country fallback for {country}")
            
            if country in self.districts_by_country:
                district_codes = self.districts_by_country[country]
                n_districts_affected = len(district_codes)
                self.logger.info(f"Applied fallback: found {n_districts_affected} districts for {country}")
            else:
                district_codes = []
                n_districts_affected = 0
                self.logger.warning(f"No districts found for country {country}")
        
        # Parse datetime fields
        disaster_start_time = self._parse_datetime(event.get('disaster_start_time'))
        disaster_end_time = self._parse_datetime(event.get('disaster_end_time'))
        
        # Build processed event with all required fields
        processed_event = {
            'event_id': event_id,
            'disaster_type': disaster_type,
            'region': region,
            'country': country,
            'district_codes': district_codes,
            'n_districts_affected': n_districts_affected,
            'is_district_missing': is_district_missing,
            'num_affected': event.get('num_affected'),
            'severity_level_display': None,  # Not available for predicted events
            'alert_type': event.get('alert_type'),
            'disaster_start_time': disaster_start_time,
            'disaster_end_time': disaster_end_time,
            'is_forecast': 1,  # All predicted events are forecasts
            
            # Numeric fields from the event data (23 fields as shown in image)
            'appeal_num_beneficiaries': event.get('appeal_num_beneficiaries'),
            'appeal_amount_requested': event.get('appeal_amount_requested'),
            'appeal_amount_funded': event.get('appeal_amount_funded'),
            'num_injured': event.get('num_injured'),
            'num_dead': event.get('num_dead'),
            'num_missing': event.get('num_missing'),
            'num_displaced': event.get('num_displaced'),
            'num_assisted': event.get('num_assisted'),
            'num_localstaff': event.get('num_localstaff'),
            'num_volunteers': event.get('num_volunteers'),
            'num_expats_delegates': event.get('num_expats_delegates'),
            'epi_num_dead': event.get('epi_num_dead'),
            'epi_cases': event.get('epi_cases'),
            'epi_suspected_cases': event.get('epi_suspected_cases'),
            'epi_probable_cases': event.get('epi_probable_cases'),
            'epi_confirmed_cases': event.get('epi_confirmed_cases'),
            'epi_cases_since_last_fr': event.get('epi_cases_since_last_fr'),
            'epi_deaths_since_last_fr': event.get('epi_deaths_since_last_fr'),
            'num_rdrt': event.get('num_rdrt'),
            'num_fact': event.get('num_fact'),
            'num_ifrc_staff': event.get('num_ifrc_staff'),
            'eru_basic_health_care_units': event.get('eru_basic_health_care_units'),
            'eru_deployment_hospital_units': event.get('eru_deployment_hospital_units')
        }
        
        return processed_event
    
    def process_predicted_events(self) -> List[Dict[str, Any]]:
        """Process all predicted events."""
        self.logger.info("Starting predicted events preprocessing")
        
        # Load predicted events
        predicted_events = self._load_predicted_events()
        
        if not predicted_events:
            self.logger.warning("No predicted events to process")
            return []
        
        # Process each event
        processed_events = []
        districts_found = 0
        districts_missing = 0
        
        for event in predicted_events:
            event_id = event.get('event_id')
            
            try:
                processed_event = self._process_predicted_event(event)
                processed_events.append(processed_event)
                
                # Track district mapping statistics
                if processed_event['is_district_missing'] == 0:
                    districts_found += 1
                else:
                    districts_missing += 1
                    
            except Exception as e:
                self.logger.error(f"Error processing event {event_id}: {e}")
                continue
        
        self.logger.info(f"Processed {len(processed_events)} predicted events")
        self.logger.info(f"Districts found: {districts_found}, Districts missing: {districts_missing}")
        
        return processed_events
    
    def save_processed_data(self, processed_events: List[Dict[str, Any]]) -> str:
        """Save processed predicted events to JSON file."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"preprocessing_predicted_events_{timestamp}.json"
        file_path = os.path.join(self.interim_data_path, filename)
        
        # Prepare final data structure
        processed_data = {
            'metadata': {
                'processing_date': datetime.now().isoformat(),
                'total_events_processed': len(processed_events),
                'districts_mapped': sum(1 for event in processed_events if event['is_district_missing'] == 0),
                'districts_missing': sum(1 for event in processed_events if event['is_district_missing'] == 1),
                'coordinate_to_district_mapping': True,
                'data_type': 'preprocessed_predicted_events'
            },
            'processed_events': processed_events
        }
        
        save_json(processed_data, file_path)
        self.logger.info(f"Processed predicted events saved to: {filename}")
        
        return file_path
    
    def run_preprocessing(self) -> str:
        """Run the complete predicted events preprocessing process."""
        self.logger.info("Starting IFRC Predicted Events preprocessing")
        
        try:
            # Process predicted events
            processed_events = self.process_predicted_events()
            
            if not processed_events:
                self.logger.warning("No predicted events to process")
                return ""
            
            # Save processed data
            file_path = self.save_processed_data(processed_events)
            
            self.logger.info(f"Predicted events preprocessing completed successfully")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in predicted events preprocessing: {e}")
            raise


def main():
    """Main function to run predicted events preprocessing."""
    preprocessor = PredictedEventsPreprocessor()
    file_path = preprocessor.run_preprocessing()
    
    if file_path:
        print(f"\\nPredicted Events Preprocessing Completed!")
        print(f"Created file: {os.path.basename(file_path)}")
    else:
        print(f"\\nPreprocessing failed or no data to process.")


if __name__ == "__main__":
    main()