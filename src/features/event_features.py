import os
import glob
import pandas as pd
import numpy as np
from datetime import datetime
from typing import Dict, List, Any, Optional

from src.common.utils import setup_logging, ensure_directory


class EventFeaturesExtractor:
    """Extract comprehensive features from event data for analysis."""
    
    def __init__(self, project_root: str = None):
        if project_root is None:
            self.project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
        else:
            self.project_root = project_root
        
        self.logger = setup_logging('event_features_extractor')
        
        # Data paths
        self.features_data_path = os.path.join(self.project_root, "data", "features")
        self.processed_data_path = os.path.join(self.project_root, "data", "processed")
        self.output_path = os.path.join(self.features_data_path, "event_features")
        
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
        
        # Load processed_events
        events_dir = os.path.join(self.processed_data_path, "processed_events")
        events_pattern = "processed_events_*.csv"
        events_file = self._find_latest_file(events_pattern, events_dir)
        if not events_file:
            raise FileNotFoundError(f"No file matching {events_pattern} found in {events_dir}")
        
        # Load processed_predicted_events
        pred_dir = os.path.join(self.processed_data_path, "processed_predicted_events")
        pred_pattern = "processed_predicted_events_*.csv"
        pred_file = self._find_latest_file(pred_pattern, pred_dir)
        if not pred_file:
            raise FileNotFoundError(f"No file matching {pred_pattern} found in {pred_dir}")
        
        # Load linked_events
        linked_dir = os.path.join(self.features_data_path, "event_district_links")
        linked_pattern = "linked_events_*.csv"
        linked_file = self._find_latest_file(linked_pattern, linked_dir)
        if not linked_file:
            raise FileNotFoundError(f"No file matching {linked_pattern} found in {linked_dir}")
        
        self.logger.info(f"Loading historical events: {os.path.basename(events_file)}")
        events_df = pd.read_csv(events_file)
        
        self.logger.info(f"Loading predicted events: {os.path.basename(pred_file)}")
        pred_df = pd.read_csv(pred_file)
        
        self.logger.info(f"Loading linked events: {os.path.basename(linked_file)}")
        linked_df = pd.read_csv(linked_file)
        
        self.logger.info(f"Loaded {len(events_df)} historical events")
        self.logger.info(f"Loaded {len(pred_df)} predicted events")
        self.logger.info(f"Loaded {len(linked_df)} linked event-district pairs")
        
        return events_df, pred_df, linked_df
    
    def extract_country_frequency(self, events_df: pd.DataFrame, pred_df: pd.DataFrame, linked_df: pd.DataFrame) -> Dict[str, int]:
        """Extract event frequency by country from linked events data."""
        self.logger.info("Extracting country frequency data...")
        
        # Get unique events by country_iso3
        country_freq = {}
        
        # Count historical events per country
        hist_events = linked_df[linked_df['is_forecast'] == 0].drop_duplicates(subset=['event_id'])
        hist_country_counts = hist_events.groupby('country_iso3').size().to_dict()
        
        # Count predicted events per country  
        pred_events = linked_df[linked_df['is_forecast'] == 1].drop_duplicates(subset=['event_id'])
        pred_country_counts = pred_events.groupby('country_iso3').size().to_dict()
        
        # Combine counts
        all_countries = set(hist_country_counts.keys()) | set(pred_country_counts.keys())
        for country in all_countries:
            if pd.notna(country):  # Skip None values
                country_freq[country] = hist_country_counts.get(country, 0) + pred_country_counts.get(country, 0)
        
        self.logger.info(f"Extracted frequency data for {len(country_freq)} countries")
        return country_freq
    
    def extract_time_features(self, timestamp_str: Any) -> Dict[str, Any]:
        """Extract time-based features from disaster_start_time."""
        # Handle various missing value representations
        if (pd.isna(timestamp_str) or 
            timestamp_str is None or 
            str(timestamp_str).strip() == '' or
            str(timestamp_str).strip() == '0' or
            timestamp_str == 0):
            return {
                'Event_year': None,
                'Event_month': None,
                'Event_weekofyear': None,
                'Event_dayofweek': None,
                'Event_duration_days': None
            }
        
        try:
            # Convert to string and parse timestamp with timezone support
            timestamp_str = str(timestamp_str)
            dt = pd.to_datetime(timestamp_str, utc=True)
            
            # Check if parsing resulted in a valid datetime
            if pd.isna(dt):
                raise ValueError("Parsing resulted in NaT")
            
            # Handle isocalendar() compatibility (returns tuple in some Python versions)
            try:
                iso_calendar = dt.isocalendar()
                if hasattr(iso_calendar, 'week'):
                    week_number = iso_calendar.week
                else:
                    week_number = iso_calendar[1]  # tuple format: (year, week, weekday)
            except:
                week_number = None
            
            return {
                'Event_year': int(dt.year),
                'Event_month': int(dt.month),
                'Event_weekofyear': int(week_number) if week_number is not None else None,
                'Event_dayofweek': int(dt.dayofweek),  # 0=Monday, 6=Sunday
                'Event_duration_days': None  # Will be calculated later if end_time available
            }
        except Exception as e:
            self.logger.debug(f"Failed to parse timestamp '{timestamp_str}' (type: {type(timestamp_str)}): {e}")
            return {
                'Event_year': None,
                'Event_month': None,
                'Event_weekofyear': None,
                'Event_dayofweek': None,
                'Event_duration_days': None
            }
    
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
    
    def load_disaster_type_mapping(self) -> Dict[int, str]:
        """Load disaster type ID to name mapping."""
        try:
            disaster_types_files = glob.glob(os.path.join(self.project_root, "data", "raw", "disaster_types", "raw_disaster_types_*.json"))
            if not disaster_types_files:
                return {}
            
            disaster_types_file = max(disaster_types_files, key=os.path.getmtime)
            
            import json
            with open(disaster_types_file, 'r', encoding='utf-8') as f:
                disaster_types_data = json.load(f)
            
            id_to_name = {}
            for dtype in disaster_types_data.get('disaster_types', []):
                name = dtype.get('name')
                dtype_id = dtype.get('id')
                if name and dtype_id is not None:
                    id_to_name[dtype_id] = name
            
            return id_to_name
        except Exception as e:
            self.logger.warning(f"Failed to load disaster type mapping: {e}")
            return {}
    
    def extract_severity_level(self, row: pd.Series) -> Optional[int]:
        """Extract severity level as numeric code from one-hot encoded columns."""
        severity_mapping = {
            'severity_level_yellow': 1,
            'severity_level_orange': 2, 
            'severity_level_red': 3
        }
        
        for field, code in severity_mapping.items():
            if field in row and row[field] == 1:
                return code
        return None
    
    def extract_alert_level(self, row: pd.Series) -> Optional[int]:
        """Extract alert level as numeric code from encoded columns."""
        alert_mapping = {
            'alert_type_green': 1,
            'alert_type_orange': 2,
            'alert_type_red': 3
        }
        
        # Check which alert has the highest value (in case of non-standard encoding)
        alert_values = {}
        for field, code in alert_mapping.items():
            if field in row:
                try:
                    value = float(row[field])
                    if value > 0:  # Any positive value indicates this alert type
                        alert_values[code] = value
                except (ValueError, TypeError):
                    continue
        
        # Return the alert code with highest value, or None if no positive values
        if alert_values:
            return max(alert_values.items(), key=lambda x: x[1])[0]
        return None
    
    def extract_disaster_type(self, row: pd.Series, disaster_type_mapping: Dict[int, str]) -> Optional[int]:
        """Extract main disaster type ID from one-hot encoded columns."""
        for dtype_id, dtype_name in disaster_type_mapping.items():
            field = f'disaster_type_{dtype_id}'
            if field in row and row[field] == 1:
                return dtype_id  # Return the ID instead of the name
        return None
    
    def create_event_features(self, events_df: pd.DataFrame, pred_df: pd.DataFrame, linked_df: pd.DataFrame) -> pd.DataFrame:
        """Create comprehensive event features dataset."""
        self.logger.info("Creating event features dataset...")
        
        # Combine historical and predicted events
        events_df['is_forecast'] = 0
        pred_df['is_forecast'] = 1
        combined_events = pd.concat([events_df, pred_df], ignore_index=True)
        
        # Load disaster type mapping
        disaster_type_mapping = self.load_disaster_type_mapping()
        
        # Extract country frequency
        country_freq = self.extract_country_frequency(events_df, pred_df, linked_df)
        
        # Get ISO3 mapping from linked data
        event_to_iso3 = linked_df.drop_duplicates(subset=['event_id']).set_index('event_id')['country_iso3'].to_dict()
        
        # Get district statistics from linked data
        district_stats = linked_df.groupby('event_id').agg({
            'n_districts_affected': 'first',  # Should be same for all rows of same event
            'district_codes': 'count'  # Count non-null district codes
        }).rename(columns={'district_codes': 'actual_districts_count'})
        
        features_list = []
        
        for idx, row in combined_events.iterrows():
            event_id = row['event_id']
            
            # Basic information
            features = {
                'Event_id': event_id,
                'is_forecast': row['is_forecast'],
                'Region': row.get('region'),
                'iso3': event_to_iso3.get(event_id)
            }
            
            # Event country frequency
            country_iso3 = event_to_iso3.get(event_id)
            features['Event_country_frequency'] = country_freq.get(country_iso3, 0) if pd.notna(country_iso3) else 0
            
            # District statistics
            if event_id in district_stats.index:
                features['n_districts_affected'] = district_stats.loc[event_id, 'n_districts_affected']
                # Log transformation
                features['Log1p_n_districts_affected'] = self.safe_log_transform(features['n_districts_affected'])
                features['Is_district_missing'] = row.get('is_district_missing', 1)
            else:
                features['n_districts_affected'] = 0
                features['Log1p_n_districts_affected'] = None
                features['Is_district_missing'] = 1
            
            # Time features
            disaster_start_time = row.get('disaster_start_time')
            if event_id in ['HIST_5034', 'HIST_5022', 'HIST_5032']:  # Debug first few events
                self.logger.info(f"DEBUG: Event {event_id} disaster_start_time: '{disaster_start_time}' (type: {type(disaster_start_time)})")
            
            time_features = self.extract_time_features(disaster_start_time)
            if event_id in ['HIST_5034', 'HIST_5022', 'HIST_5032']:
                self.logger.info(f"DEBUG: Event {event_id} extracted time_features: {time_features}")
            
            features.update(time_features)
            
            # Duration (if disaster_end_time available)
            end_time = row.get('disaster_end_time')
            start_time = row.get('disaster_start_time')
            
            # Check if both times are valid (not None, 0, empty string, or NaN)
            start_valid = (pd.notna(start_time) and str(start_time).strip() not in ['', '0'] and start_time != 0)
            end_valid = (pd.notna(end_time) and str(end_time).strip() not in ['', '0'] and end_time != 0)
            
            if start_valid and end_valid:
                try:
                    start_dt = pd.to_datetime(str(start_time), utc=True)
                    end_dt = pd.to_datetime(str(end_time), utc=True)
                    
                    # Check if parsing was successful
                    if pd.notna(start_dt) and pd.notna(end_dt):
                        duration = (end_dt - start_dt).days
                        features['Event_duration_days'] = max(0, int(duration))
                        features['is_duration_missing'] = 0
                    else:
                        features['Event_duration_days'] = None
                        features['is_duration_missing'] = 1
                except Exception as e:
                    self.logger.debug(f"Failed to calculate duration for event {event_id}: {e}")
                    features['Event_duration_days'] = None
                    features['is_duration_missing'] = 1
            else:
                features['Event_duration_days'] = None
                features['is_duration_missing'] = 1
            
            # Numerical fields with log transformation
            numerical_fields = ['num_affected', 'num_dead', 'num_injured', 'num_displaced', 'num_missing']
            
            for field in numerical_fields:
                value = row.get(field)
                features[f'Log1p_{field}'] = self.safe_log_transform(value)
                features[f'is_{field}_missing'] = self.is_missing_indicator(value)
            
            # Severity and alert levels
            severity_level = self.extract_severity_level(row)
            alert_level = self.extract_alert_level(row)
            
            features['severity_level'] = severity_level
            features['alert_level'] = alert_level
            
            # Debug extraction for first few events of each type
            if event_id in ['HIST_5034', 'HIST_5022', 'HIST_5032'] or event_id.startswith('FCAST_'):
                severity_values = {
                    'severity_level_yellow': row.get('severity_level_yellow'),
                    'severity_level_orange': row.get('severity_level_orange'),
                    'severity_level_red': row.get('severity_level_red')
                }
                alert_values = {
                    'alert_type_green': row.get('alert_type_green'),
                    'alert_type_orange': row.get('alert_type_orange'), 
                    'alert_type_red': row.get('alert_type_red')
                }
                event_type = "Historical" if event_id.startswith('HIST_') else "Predicted"
                self.logger.info(f"DEBUG: {event_type} Event {event_id}")
                self.logger.info(f"  Severity values: {severity_values}, extracted: {severity_level}")
                self.logger.info(f"  Alert values: {alert_values}, extracted: {alert_level}")
            
            features['Main_disaster_type'] = self.extract_disaster_type(row, disaster_type_mapping)
            
            features_list.append(features)
        
        features_df = pd.DataFrame(features_list)
        self.logger.info(f"Created features for {len(features_df)} events")
        
        return features_df
    
    def save_features_data(self, features_df: pd.DataFrame) -> str:
        """Save the features dataset to CSV file."""
        timestamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        
        filename = f"event_features_{timestamp}.csv"
        file_path = os.path.join(self.output_path, filename)
        features_df.to_csv(file_path, index=False, encoding='utf-8')
        
        self.logger.info(f"Saved event features: {filename}")
        self.logger.info(f"File size: {os.path.getsize(file_path)} bytes")
        self.logger.info(f"Total events: {len(features_df)}")
        
        # Log sample of features
        if not features_df.empty:
            self.logger.info("Sample of event features:")
            sample_cols = ['Event_id', 'is_forecast', 'Region', 'iso3', 'Event_country_frequency', 
                          'n_districts_affected', 'Event_year', 'Log1p_num_affected']
            available_cols = [col for col in sample_cols if col in features_df.columns]
            if available_cols:
                self.logger.info(f"First row: {dict(features_df[available_cols].iloc[0])}")
        
        # Log statistics
        historical_count = (features_df['is_forecast'] == 0).sum()
        forecast_count = (features_df['is_forecast'] == 1).sum()
        self.logger.info(f"Historical events: {historical_count}, Forecast events: {forecast_count}")
        
        return file_path
    
    def extract_event_features(self) -> str:
        """Main method to extract event features."""
        self.logger.info("Starting event features extraction...")
        
        try:
            # Load input data
            events_df, pred_df, linked_df = self.load_input_data()
            
            # Create features
            features_df = self.create_event_features(events_df, pred_df, linked_df)
            
            # Save results
            file_path = self.save_features_data(features_df)
            
            self.logger.info("Event features extraction completed successfully!")
            return file_path
            
        except Exception as e:
            self.logger.error(f"Error in event features extraction: {e}")
            raise


def main():
    """Main function to run event features extraction."""
    extractor = EventFeaturesExtractor()
    
    try:
        file_path = extractor.extract_event_features()
        
        print("\nEvent Features Extraction Completed!")
        print(f"Features saved to: {os.path.basename(file_path)}")
        
    except Exception as e:
        print(f"\nEvent features extraction failed: {e}")


if __name__ == "__main__":
    main()