import os
import json
import pandas as pd
from pathlib import Path
from datetime import datetime, timedelta
from typing import Dict, Any, List


def ensure_directory(path: str) -> None:
    """
    Ensure that a directory exists, create it if it doesn't.
    
    Args:
        path: Directory path to create
    """
    Path(path).mkdir(parents=True, exist_ok=True)


def save_json(data: Dict[str, Any], file_path: str) -> None:
    """
    Save data to JSON file.
    
    Args:
        data: Data to save
        file_path: Path to save the file
    """
    ensure_directory(os.path.dirname(file_path))
    
    with open(file_path, 'w', encoding='utf-8') as f:
        json.dump(data, f, indent=2, ensure_ascii=False)


def load_json(file_path: str) -> Dict[str, Any]:
    """
    Load data from JSON file.
    
    Args:
        file_path: Path to the JSON file
        
    Returns:
        Loaded data
    """
    with open(file_path, 'r', encoding='utf-8') as f:
        return json.load(f)


def get_date_range(years_back: int) -> tuple:
    """
    Get date range for the last N years.
    
    Args:
        years_back: Number of years to go back
        
    Returns:
        Tuple of (start_date, end_date) in ISO format
    """
    end_date = datetime.now()
    start_date = end_date - timedelta(days=years_back * 365)
    
    return start_date.strftime('%Y-%m-%d'), end_date.strftime('%Y-%m-%d')


def flatten_list_of_dicts(data: List[Dict[str, Any]]) -> pd.DataFrame:
    """
    Convert list of dictionaries to pandas DataFrame.
    
    Args:
        data: List of dictionaries
        
    Returns:
        DataFrame with flattened data
    """
    return pd.json_normalize(data)


def setup_logging(module_name: str = None):
    """
    Setup logging configuration for specific module.
    
    Args:
        module_name: Name of the module (e.g., 'data_collection', 'preprocessing')
                    If None, uses 'general' as default
    
    Returns:
        Logger instance for the specified module
    """
    import logging
    import yaml
    
    if module_name is None:
        module_name = 'general'
    
    # Get project root directory (two levels up from current file)
    project_root = os.path.dirname(os.path.dirname(os.path.dirname(__file__)))
    config_path = os.path.join(project_root, "config.yaml")
    
    with open(config_path, 'r') as f:
        config = yaml.safe_load(f)
    
    log_config = config.get('logging', {})
    log_level = log_config.get('level', 'INFO')
    log_format = log_config.get('format', '%(asctime)s - %(name)s - %(levelname)s - %(message)s')
    
    # Generate log file path based on module name
    logs_dir = config.get('paths', {}).get('logs', 'logs')
    # Convert to absolute path based on project root
    logs_dir = os.path.join(project_root, logs_dir)
    log_file = os.path.join(logs_dir, f'{module_name}.log')
    
    ensure_directory(logs_dir)
    
    # Create logger for this specific module
    logger = logging.getLogger(module_name)
    
    # Clear any existing handlers to avoid duplication
    logger.handlers.clear()
    
    # Set log level
    logger.setLevel(getattr(logging, log_level))
    
    # Create formatter
    formatter = logging.Formatter(log_format)
    
    # File handler
    file_handler = logging.FileHandler(log_file, encoding='utf-8')
    file_handler.setFormatter(formatter)
    logger.addHandler(file_handler)
    
    # Console handler
    console_handler = logging.StreamHandler()
    console_handler.setFormatter(formatter)
    logger.addHandler(console_handler)
    
    # Prevent propagation to root logger to avoid duplication
    logger.propagate = False
    
    return logger