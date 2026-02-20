import argparse 
import logging 
import time 
from typing import Dict, List, Optional 
#allows user-friendly command line interfaces, flexible logging system for apps and libraries,  
#measures time executing/delays, readability and maintainability 

import pandas as pd 
import requests 
import requests_cache 
import json 
import re 
from bs4 import BeautifulSoup 
from pydantic import BaseModel, Field, ValidationError 


CTA_REFERENCE: Dict[str, str] = { 
    "Applied Artificial Intelligence": "AAI, machine learning, autonomous systems, and human-machine teaming.", 
    "Biomanufacturing": "", 
    "Quantum and Battlefield Information Dominance" : 
    "Contested Logistics Technologies": "", 
    "Scaled Directed Energy": "", 
    "Scaled Hypersonics": "", 
}