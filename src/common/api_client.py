import requests
import time
import os
import yaml
from typing import Dict, Any, Optional
from datetime import datetime, timedelta


class IFRCAPIClient:
    """IFRC API client for data collection."""
    
    def __init__(self, config_path: str = None):
        if config_path is None:
            # Get project root directory (two levels up from current file)
            project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
            config_path = os.path.join(project_root, "config.yaml")
        
        with open(config_path, 'r', encoding='utf-8') as file:
            self.config = yaml.safe_load(file)
        
        self.base_url = self.config['api']['ifrc']['base_url']
        self.endpoints = self.config['api']['ifrc']['endpoints']
        self.rate_limit = self.config['api']['ifrc']['rate_limit']
        
        # Get auth info from environment
        self.token = os.getenv(self.config['api']['ifrc']['auth']['token_env'])
        self.username = os.getenv(self.config['api']['ifrc']['auth']['username_env'])
        self.password = os.getenv(self.config['api']['ifrc']['auth']['password_env'])
        
        self.session = requests.Session()
        self._setup_auth()
        self.last_request_time = 0
    
    def _setup_auth(self):
        """Setup authentication headers."""
        if self.token:
            self.session.headers.update({
                'Authorization': f'Token {self.token}',
                'Content-Type': 'application/json'
            })
    
    def _rate_limit_wait(self):
        """Implement rate limiting."""
        current_time = time.time()
        time_since_last = current_time - self.last_request_time
        min_interval = 60.0 / self.rate_limit['requests_per_minute']
        
        if time_since_last < min_interval:
            sleep_time = min_interval - time_since_last
            time.sleep(sleep_time)
        
        self.last_request_time = time.time()
    
    def make_request(self, endpoint: str, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """
        Make API request with rate limiting and error handling.
        
        Args:
            endpoint: API endpoint path
            params: Query parameters
            
        Returns:
            API response data
        """
        self._rate_limit_wait()
        
        url = f"{self.base_url}{endpoint}"
        max_retries = self.config['data_collection']['max_retries']
        timeout = self.config['data_collection']['timeout']
        
        for attempt in range(max_retries + 1):
            try:
                response = self.session.get(url, params=params, timeout=timeout)
                response.raise_for_status()
                return response.json()
            
            except requests.exceptions.RequestException as e:
                if attempt < max_retries:
                    retry_delay = self.rate_limit['retry_delay'] * (2 ** attempt)
                    print(f"Request failed, retrying in {retry_delay}s... (attempt {attempt + 1}/{max_retries + 1})")
                    time.sleep(retry_delay)
                else:
                    raise e
    
    def get_events(self, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """Get events from IFRC API."""
        return self.make_request(self.endpoints['events'], params)
    
    def get_countries(self, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """Get countries from IFRC API.""" 
        return self.make_request(self.endpoints['countries'], params)
    
    def get_regions(self, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """Get regions from IFRC API."""
        return self.make_request(self.endpoints['regions'], params)
    
    def get_districts(self, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """Get districts from IFRC API."""
        return self.make_request(self.endpoints['districts'], params)
    
    def get_field_reports(self, params: Dict[str, Any] = None) -> Dict[str, Any]:
        """Get field reports from IFRC API."""
        return self.make_request(self.endpoints['field_reports'], params)