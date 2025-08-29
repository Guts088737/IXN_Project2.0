import os
import json
import glob
from datetime import datetime
from typing import Dict, Any, List, Optional, Tuple
import pandas as pd
from dateutil import parser

from common.utils import save_json, setup_logging, ensure_directory, load_json


class EventsPreprocessor:
    """Preprocessor for combining and cleaning IFRC events and field reports data."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('preprocessing')
        
        # Data paths
        self.raw_data_path = os.path.join(self.project_root, "data", "raw")
        self.interim_data_path = os.path.join(self.project_root, "data", "interim", "preprocessing_events")
        
        # Ensure output directory exists
        ensure_directory(self.interim_data_path)
        
        # Load reference data
        self.regions_map = self._load_regions_map()
        self.disaster_types_map = self._load_disaster_types_map()
        self.districts_by_country = self._load_districts_by_country()
    
    def _load_regions_map(self) -> Dict[int, str]:
        """Load regions mapping from ID to name."""
        try:
            regions_files = glob.glob(os.path.join(self.raw_data_path, "regions", "raw_regions_*.json"))
            if not regions_files:
                self.logger.warning("No regions file found")
                return {}
            
            # Load the most recent regions file
            regions_file = max(regions_files, key=os.path.getmtime)
            regions_data = load_json(regions_file)
            
            regions_map = {}
            for region in regions_data.get('regions', []):
                region_id = region.get('id')
                region_name = region.get('region_name', region.get('name', 'Unknown'))
                if region_id is not None:
                    regions_map[region_id] = region_name
            
            self.logger.info(f"Loaded {len(regions_map)} regions: {regions_map}")
            return regions_map
            
        except Exception as e:
            self.logger.error(f"Error loading regions map: {e}")
            return {}
    
    def _load_disaster_types_map(self) -> Dict[int, str]:
        """Load disaster types mapping from ID to name."""
        try:
            disaster_types_files = glob.glob(os.path.join(self.raw_data_path, "disaster_types", "raw_disaster_types_*.json"))
            if not disaster_types_files:
                self.logger.warning("No disaster types file found")
                return {}
            
            # Load the most recent disaster types file
            disaster_types_file = max(disaster_types_files, key=os.path.getmtime)
            disaster_types_data = load_json(disaster_types_file)
            
            disaster_types_map = {}
            for dtype in disaster_types_data.get('disaster_types', []):
                dtype_id = dtype.get('id')
                dtype_name = dtype.get('name', 'Unknown')
                if dtype_id is not None:
                    disaster_types_map[dtype_id] = dtype_name
            
            self.logger.info(f"Loaded {len(disaster_types_map)} disaster types")
            return disaster_types_map
            
        except Exception as e:
            self.logger.error(f"Error loading disaster types map: {e}")
            return {}
    
    def _load_districts_by_country(self) -> Dict[str, List[str]]:
        """Load districts mapping by country name."""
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
            self.logger.info(f"Loaded districts for {total_countries} countries, total {total_districts} districts")
            
            return districts_by_country
            
        except Exception as e:
            self.logger.error(f"Error loading districts map: {e}")
            return {}
    
    def _load_events_by_year(self, year: str) -> List[Dict[str, Any]]:
        """Load events data for a specific year."""
        events_file = os.path.join(self.raw_data_path, "events", f"raw_events_{year}_*.json")
        events_files = glob.glob(events_file)
        
        if not events_files:
            self.logger.warning(f"No events file found for year {year}")
            return []
        
        events_file = max(events_files, key=os.path.getmtime)
        events_data = load_json(events_file)
        return events_data.get('events', [])
    
    def _load_field_reports_by_year(self, year: str) -> List[Dict[str, Any]]:
        """Load field reports data for a specific year."""
        field_reports_file = os.path.join(self.raw_data_path, "field_reports", f"raw_field_reports_list_{year}_*.json")
        field_reports_files = glob.glob(field_reports_file)
        
        if not field_reports_files:
            self.logger.warning(f"No field reports file found for year {year}")
            return []
        
        field_reports_file = max(field_reports_files, key=os.path.getmtime)
        field_reports_data = load_json(field_reports_file)
        return field_reports_data.get('field_reports', [])
    
    def _get_latest_field_report_for_event(self, event_id: int, field_reports: List[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Get the latest field report for a specific event ID."""
        event_reports = []
        
        for report in field_reports:
            if report.get('event') == event_id:
                event_reports.append(report)
        
        if not event_reports:
            return None
        
        # Sort by updated_at or created_at to get the latest
        def get_sort_date(report):
            updated_at = report.get('updated_at')
            created_at = report.get('created_at')
            return updated_at or created_at or '1900-01-01'
        
        latest_report = max(event_reports, key=get_sort_date)
        return latest_report
    
    def _extract_districts_info(self, field_report: Dict[str, Any]) -> Tuple[int, List[str]]:
        """Extract district information from field report and return count and codes list."""
        district_codes = []
        districts_details = field_report.get('districts_details', [])
        
        for district in districts_details:
            if isinstance(district, dict):
                code = district.get('code', '')
                if code and code.strip():  # Only add non-empty codes
                    district_codes.append(code.strip())
        
        # Remove duplicates while preserving order
        unique_district_codes = []
        seen = set()
        for code in district_codes:
            if code not in seen:
                unique_district_codes.append(code)
                seen.add(code)
        
        n_districts_affected = len(unique_district_codes)
        return n_districts_affected, unique_district_codes
    
    def _get_max_value(self, *values) -> Optional[int]:
        """Get maximum value from multiple numeric fields, handling None values."""
        numeric_values = []
        for val in values:
            if val is not None:
                try:
                    # Handle both string and numeric types
                    if isinstance(val, (int, float)):
                        if val >= 0:  # Only positive numbers
                            numeric_values.append(int(val))
                    elif isinstance(val, str) and val.strip() and val.strip().isdigit():
                        numeric_values.append(int(val.strip()))
                except (ValueError, TypeError):
                    continue
        
        return max(numeric_values) if numeric_values else None
    
    def _parse_datetime(self, date_str: str) -> Optional[str]:
        """Parse datetime string and return ISO format string."""
        if not date_str:
            return None
        
        try:
            # Parse the datetime string
            parsed_date = parser.parse(date_str)
            # Return in ISO format
            return parsed_date.isoformat()
        except (ValueError, TypeError, parser.ParserError):
            return None
    
    def _process_event_with_field_report(self, event: Dict[str, Any], field_report: Optional[Dict[str, Any]]) -> Optional[Dict[str, Any]]:
        """Process a single event with its corresponding field report."""
        # Extract basic event info
        event_id = event.get('id')
        
        # Disaster type
        dtype = event.get('dtype', {})
        disaster_type = dtype.get('name', 'Unknown') if isinstance(dtype, dict) else 'Unknown'
        
        # Filter out events with 'unknown' disaster type (case insensitive)
        if disaster_type.lower() == 'unknown':
            self.logger.debug(f"Skipping event {event_id} with unknown disaster type")
            return None
        
        # Region (from first country)
        countries = event.get('countries', [])
        region_id = None
        country_name = 'Unknown'
        if countries and len(countries) > 0:
            first_country = countries[0]
            region_id = first_country.get('region')
            country_name = first_country.get('name', 'Unknown')
        
        region_name = self.regions_map.get(region_id, 'Unknown') if region_id is not None else 'Unknown'
        
        # Appeals info
        appeals = event.get('appeals', [])
        appeal_num_beneficiaries = None
        appeal_amount_requested = None
        appeal_amount_funded = None
        
        if appeals and len(appeals) > 0:
            # Take the first appeal or the one with most recent data
            appeal = appeals[0]
            appeal_num_beneficiaries = appeal.get('num_beneficiaries')
            appeal_amount_requested = appeal.get('amount_requested')
            appeal_amount_funded = appeal.get('amount_funded')
        
        # Base processed event data with correct data types
        processed_event = {
            'event_id': f'HIST_{event_id}' if event_id is not None else None,
            'disaster_type': disaster_type,
            'region': region_name,
            'country': country_name,
            'n_districts_affected': 0,  # Will be updated if field report exists
            'district_codes': [],       # Will be updated if field report exists
            'is_district_missing': 1,   # Will be updated based on district availability
            'num_affected': event.get('num_affected'),
            'severity_level_display': event.get('ifrc_severity_level_display'),
            'disaster_start_time': self._parse_datetime(event.get('disaster_start_date')),
            'disaster_end_time': None,  # Historical events don't have end time
            'is_forecast': 0,          # Historical events are not forecasts
            'alert_type': None,        # Original data doesn't have alert type
            'appeal_num_beneficiaries': appeal_num_beneficiaries,
            'appeal_amount_requested': appeal_amount_requested,
            'appeal_amount_funded': appeal_amount_funded
        }
        
        # Add field report data if available
        if field_report:
            # Districts info - extract count and codes
            n_districts_affected, district_codes = self._extract_districts_info(field_report)
            
            # Check if district info is missing and apply fallback mechanism
            if n_districts_affected == 0 and not district_codes:
                # District info is missing, set flag and apply fallback
                processed_event['is_district_missing'] = 1
                self.logger.debug(f"No district info for event {event_id}, applying country fallback for {country_name}")
                if country_name in self.districts_by_country:
                    district_codes = self.districts_by_country[country_name]
                    n_districts_affected = len(district_codes)
                    self.logger.info(f"Applied fallback: found {n_districts_affected} districts for {country_name}")
            else:
                # District info is available
                processed_event['is_district_missing'] = 0
            
            processed_event['n_districts_affected'] = n_districts_affected
            processed_event['district_codes'] = district_codes
            
            # Numeric fields with max comparison across three sources (IFRC, GOV, OTHER)
            processed_event.update({
                'num_affected': self._get_max_value(
                    field_report.get('num_affected'),  # IFRC source
                    field_report.get('gov_num_affected'),  # GOV source  
                    field_report.get('other_num_affected')  # OTHER source
                ),
                'num_injured': self._get_max_value(
                    field_report.get('num_injured'),  # IFRC source
                    field_report.get('gov_num_injured'),  # GOV source
                    field_report.get('other_num_injured')  # OTHER source
                ),
                'num_dead': self._get_max_value(
                    field_report.get('num_dead'),  # IFRC source
                    field_report.get('gov_num_dead'),  # GOV source
                    field_report.get('other_num_dead')  # OTHER source
                ),
                'num_missing': self._get_max_value(
                    field_report.get('num_missing'),  # IFRC source
                    field_report.get('gov_num_missing'),  # GOV source
                    field_report.get('other_num_missing')  # OTHER source
                ),
                'num_displaced': self._get_max_value(
                    field_report.get('num_displaced'),  # IFRC source
                    field_report.get('gov_num_displaced'),  # GOV source
                    field_report.get('other_num_displaced')  # OTHER source
                ),
                'num_assisted': self._get_max_value(
                    field_report.get('num_assisted'),  # IFRC source
                    field_report.get('gov_num_assisted'),  # GOV source
                    field_report.get('other_num_assisted')  # OTHER source
                ),
                'num_localstaff': field_report.get('num_localstaff'),
                'num_volunteers': field_report.get('num_volunteers'),
                'num_expats_delegates': field_report.get('num_expats_delegates'),
                'epi_num_dead': field_report.get('epi_num_dead'),
                'epi_cases': field_report.get('epi_cases'),
                'epi_suspected_cases': field_report.get('epi_suspected_cases'),
                'epi_probable_cases': field_report.get('epi_probable_cases'),
                'epi_confirmed_cases': field_report.get('epi_confirmed_cases'),
                'epi_cases_since_last_fr': field_report.get('epi_cases_since_last_fr'),
                'epi_deaths_since_last_fr': field_report.get('epi_deaths_since_last_fr'),
                'num_rdrt': field_report.get('num_rdrt'),
                'num_fact': field_report.get('num_fact'),
                'num_ifrc_staff': field_report.get('num_ifrc_staff'),
                'eru_basic_health_care_units': field_report.get('eru_basic_health_care_units'),
                'eru_deployment_hospital_units': field_report.get('eru_deployment_hospital_units')
            })
        else:
            # No field report - district info is missing, apply fallback mechanism
            processed_event['is_district_missing'] = 1
            self.logger.debug(f"No field report for event {event_id}, applying country fallback for {country_name}")
            if country_name in self.districts_by_country:
                district_codes = self.districts_by_country[country_name]
                n_districts_affected = len(district_codes)
                processed_event['n_districts_affected'] = n_districts_affected
                processed_event['district_codes'] = district_codes
                self.logger.info(f"Applied fallback: found {n_districts_affected} districts for {country_name}")
            # Keep default values if no country fallback available
            
            # Add empty field report fields
            field_report_fields = [
                'num_injured', 'num_dead', 'num_missing', 'num_displaced', 'num_assisted',
                'num_localstaff', 'num_volunteers', 'num_expats_delegates', 'epi_num_dead',
                'epi_cases', 'epi_suspected_cases', 'epi_probable_cases', 'epi_confirmed_cases',
                'epi_cases_since_last_fr', 'epi_deaths_since_last_fr', 'num_rdrt', 'num_fact',
                'num_ifrc_staff', 'eru_basic_health_care_units', 'eru_deployment_hospital_units'
            ]
            
            for field in field_report_fields:
                processed_event[field] = None
        
        return processed_event
    
    def process_year(self, year: str) -> Dict[str, Any]:
        """Process events and field reports for a specific year."""
        self.logger.info(f"Processing events and field reports for year {year}")
        
        # Load data for the year
        events = self._load_events_by_year(year)
        field_reports = self._load_field_reports_by_year(year)
        
        self.logger.info(f"Loaded {len(events)} events and {len(field_reports)} field reports for {year}")
        
        # Process each event
        processed_events = []
        events_with_reports = 0
        filtered_unknown_events = 0
        
        for event in events:
            event_id = event.get('id')
            if event_id is None:
                continue
            
            # Find latest field report for this event
            latest_field_report = self._get_latest_field_report_for_event(event_id, field_reports)
            
            if latest_field_report:
                events_with_reports += 1
            
            # Process event with field report
            processed_event = self._process_event_with_field_report(event, latest_field_report)
            
            # Skip events that were filtered out (unknown disaster type)
            if processed_event is None:
                filtered_unknown_events += 1
                continue
                
            processed_events.append(processed_event)
        
        self.logger.info(f"Processed {len(processed_events)} events, {events_with_reports} had field reports")
        self.logger.info(f"Filtered out {filtered_unknown_events} events with unknown disaster type")
        
        # Prepare final data structure
        processed_data = {
            'metadata': {
                'processing_date': datetime.now().isoformat(),
                'year': year,
                'total_events_processed': len(processed_events),
                'events_with_field_reports': events_with_reports,
                'events_without_field_reports': len(processed_events) - events_with_reports,
                'source_events_count': len(events),
                'source_field_reports_count': len(field_reports),
                'filtered_unknown_events': filtered_unknown_events,
                'district_fallback_applied': True,
                'data_type': 'preprocessed_events'
            },
            'processed_events': processed_events
        }
        
        return processed_data
    
    def save_processed_data(self, processed_data: Dict[str, Any], year: str) -> str:
        """Save processed data to JSON file."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        filename = f"preprocessing_events_{year}_{timestamp}.json"
        file_path = os.path.join(self.interim_data_path, filename)
        
        save_json(processed_data, file_path)
        self.logger.info(f"Processed data for {year} saved to: {file_path}")
        
        return file_path
    
    def process_all_years(self) -> List[str]:
        """Process all available years."""
        self.logger.info("Starting preprocessing of all years")
        
        # Find all available event years
        events_files = glob.glob(os.path.join(self.raw_data_path, "events", "raw_events_*_*.json"))
        years = set()
        
        for file_path in events_files:
            filename = os.path.basename(file_path)
            if filename.startswith('raw_events_') and not filename.startswith('raw_events_index'):
                # Extract year from filename like "raw_events_2024_timestamp.json"
                parts = filename.split('_')
                if len(parts) >= 3:
                    year = parts[2]
                    if year.isdigit() and len(year) == 4:
                        years.add(year)
        
        years = sorted(years)
        self.logger.info(f"Found data for years: {years}")
        
        saved_files = []
        
        for year in years:
            try:
                processed_data = self.process_year(year)
                file_path = self.save_processed_data(processed_data, year)
                saved_files.append(file_path)
                
            except Exception as e:
                self.logger.error(f"Error processing year {year}: {e}")
                continue
        
        self.logger.info(f"Preprocessing completed. Created {len(saved_files)} files.")
        return saved_files


def main():
    """Main function to run events preprocessing."""
    preprocessor = EventsPreprocessor()
    saved_files = preprocessor.process_all_years()
    
    print("\\nEvents Preprocessing Completed!")
    print(f"Created {len(saved_files)} files:")
    for file_path in saved_files:
        print(f"  - {os.path.basename(file_path)}")


if __name__ == "__main__":
    main()