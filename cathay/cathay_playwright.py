#!/usr/bin/env python3
"""
Cathay Pacific Award Flight Search MCP Server (Playwright Version)

Uses Playwright to control browser and leverage existing user login state for queries
"""

import asyncio
import json
import logging
import re
from datetime import datetime, timedelta
from typing import Dict, List, Optional, Any
from pathlib import Path

from playwright.async_api import async_playwright, Browser, BrowserContext, Page
from mcp.server.fastmcp import FastMCP

# Configure logging
logging.basicConfig(level=logging.INFO)
logger = logging.getLogger(__name__)

# Initialize FastMCP server
mcp = FastMCP("cathay-playwright")

class CathayPlaywrightClient:
    """Cathay Pacific client using Playwright"""
    
    def __init__(self):
        self.playwright = None
        self.browser: Optional[Browser] = None
        self.context: Optional[BrowserContext] = None
        self.page: Optional[Page] = None
        self.is_logged_in = False
        
        # Browser user data directory to maintain login state
        self.user_data_dir = Path.home() / ".cathay_mcp_browser"
        
    async def __aenter__(self):
        await self.init_browser()
        return self
        
    async def __aexit__(self, exc_type, exc_val, exc_tb):
        await self.close()

    async def init_browser(self):
        """Initialize browser"""
        try:
            self.playwright = await async_playwright().start()
            
            # Launch persistent browser context to maintain login state
            self.context = await self.playwright.chromium.launch_persistent_context(
                user_data_dir=str(self.user_data_dir),
                headless=False,  # Can be changed to True to hide browser
                args=[
                    '--disable-blink-features=AutomationControlled',
                    '--disable-web-security',
                    '--disable-features=VizDisplayCompositor'
                ],
                viewport={'width': 1280, 'height': 720}
            )
            
            # Get first page or create new page
            if self.context.pages:
                self.page = self.context.pages[0]
            else:
                self.page = await self.context.new_page()
                
            logger.info("Browser initialization completed")
            
        except Exception as e:
            logger.error(f"Browser initialization failed: {e}")
            raise

    async def close(self):
        """Close browser"""
        try:
            if self.context:
                await self.context.close()
            if self.playwright:
                await self.playwright.stop()
        except Exception as e:
            logger.error(f"Failed to close browser: {e}")

    async def check_login_status(self) -> Dict[str, Any]:
        """Check login status - using API call method"""
        try:
            # First visit award tickets page to ensure correct cookies
            await self.page.goto("https://www.cathaypacific.com/cx/en_HK/book-a-trip/redeem-flights/redeem-flight-awards.html",
                                wait_until="domcontentloaded", timeout=30000)
            
            await asyncio.sleep(2)  # Wait for page to load
            
            # Use API call to check login status
            api_response = await self.page.evaluate("""
                async () => {
                    try {
                        const response = await fetch('https://api.cathaypacific.com/redibe/login/getProfile', {
                            method: 'GET',
                            headers: {
                                'Content-Type': 'application/json'
                            },
                            credentials: 'include'
                        });
                        
                        if (response.ok) {
                            const data = await response.json();
                            return {
                                success: true,
                                data: data,
                                status: response.status
                            };
                        } else {
                            return {
                                success: false,
                                status: response.status,
                                error: 'API call failed'
                            };
                        }
                    } catch (error) {
                        return {
                            success: false,
                            error: error.message
                        };
                    }
                }
            """)
            
            # Analyze API response
            if api_response.get("success") and api_response.get("data"):
                data = api_response["data"]
                
                # Check if membership number exists
                if data.get("membershipNumber"):
                    self.is_logged_in = True
                    return {
                        "logged_in": True,
                        "message": "User is logged in",
                        "membership_number": data.get("membershipNumber"),
                        "member_name": data.get("firstName", "") + " " + data.get("lastName", ""),
                        "member_tier": data.get("memberTier", ""),
                        "current_url": self.page.url
                    }
                else:
                    self.is_logged_in = False
                    return {
                        "logged_in": False,
                        "message": "User not logged in, please log in through the opened browser",
                        "login_url": "https://www.cathaypacific.com/cx/en_HK/sign-in.html",
                        "instructions": "Please complete login in the browser, then call this tool again to check status"
                    }
            else:
                # API call failed, use fallback method to check
                logger.warning(f"API call failed, using fallback method: {api_response}")
                
                # Check if current page is redirected to login page
                current_url = self.page.url
                if "sign-in" in current_url:
                    self.is_logged_in = False
                    return {
                        "logged_in": False,
                        "message": "Not logged in, login page opened automatically",
                        "current_url": current_url,
                        "api_error": api_response.get("error", "Unknown")
                    }
                
                # Check if page contains search form
                search_form = await self.page.locator('.redibe-v3-flightsearch form, .ibered__search-panel').first.count()
                
                if search_form > 0:
                    self.is_logged_in = True
                    return {
                        "logged_in": True,
                        "message": "User is logged in (confirmed through page detection)",
                        "current_url": current_url,
                        "note": "API detection failed, using page detection"
                    }
                else:
                    self.is_logged_in = False
                    return {
                        "logged_in": False,
                        "message": "Unable to determine login status, please check page manually",
                        "current_url": current_url,
                        "api_error": api_response.get("error", "Unknown")
                    }
                
        except Exception as e:
            logger.error(f"Failed to check login status: {e}")
            return {
                "logged_in": False,
                "error": f"Error occurred while checking login status: {str(e)}"
            }

    async def search_award_flights(self, origin: str, destination: str, 
                                 start_date: str, days: int = 10,
                                 cabin_class: str = "Y", adults: int = 1) -> Dict:
        """Search award flights - using API call method"""
        
        if not self.is_logged_in:
            login_result = await self.check_login_status()
            if not login_result.get("logged_in"):
                return {
                    "error": "User not logged in",
                    "login_info": login_result
                }
        
        results = []
        
        try:
            # Ensure on correct page to get proper cookies
            await self.page.goto("https://www.cathaypacific.com/cx/en_HK/book-a-trip/redeem-flights/redeem-flight-awards.html",
                                wait_until="domcontentloaded", timeout=30000)
            
            await asyncio.sleep(2)
            
            # Search day by day
            for day_offset in range(days):
                search_date = datetime.strptime(start_date, "%Y%m%d") + timedelta(days=day_offset)
                date_str = search_date.strftime("%Y%m%d")
                formatted_date = date_str  # Keep YYYYMMDD format
                
                logger.info(f"Searching {origin} -> {destination} on {date_str}")
                
                try:
                    # Use API call to search
                    flight_data = await self._perform_api_search(origin, destination, formatted_date, cabin_class, adults)
                    
                    if flight_data:
                        for flight in flight_data:
                            flight["search_date"] = date_str
                            results.append(flight)
                    
                    # Add delay to avoid too frequent requests
                    await asyncio.sleep(2)
                    
                except Exception as e:
                    logger.error(f"Search for {date_str} failed: {e}")
                    continue
            
            return {
                "origin": origin,
                "destination": destination,
                "search_period": f"{start_date} - {(datetime.strptime(start_date, '%Y%m%d') + timedelta(days=days-1)).strftime('%Y%m%d')}",
                "total_flights": len(results),
                "flights": results
            }
            
        except Exception as e:
            logger.error(f"Flight search failed: {e}")
            return {
                "error": f"Error occurred during flight search: {str(e)}"
            }

    async def _perform_api_search(self, origin: str, destination: str, date: str, 
                                cabin_class: str, adults: int) -> List[Dict]:
        """Execute search using API call"""
        
        try:
            # Build search URL
            search_url = await self.page.evaluate(f"""
                () => {{
                    // Define lang object, just like JavaScript version
                    const lang = {{
                        "ec": "HK",
                        "el": "en"
                    }};
                    
                    const target = new URL('https://api.cathaypacific.com/redibe/IBEFacade');
                    const params = new URLSearchParams();
                    params.set('ACTION', 'RED_AWARD_SEARCH');
                    params.set('ENTRYPOINT', 'https://www.cathaypacific.com/cx/' + lang.el + '_' + lang.ec + '/book-a-trip/redeem-flights/redeem-flight-awards.html');
                    params.set('ENTRYLANGUAGE', lang.el);
                    params.set('ENTRYCOUNTRY', lang.ec);
                    params.set('RETURNURL', 'https://www.cathaypacific.com/cx/' + lang.el + '_' + lang.ec + '/book-a-trip/redeem-flights/redeem-flight-awards.html?recent_search=ow');
                    params.set('ERRORURL', 'https://www.cathaypacific.com/cx/' + lang.el + '_' + lang.ec + '/book-a-trip/redeem-flights/redeem-flight-awards.html?recent_search=ow');
                    params.set('CABINCLASS', '{cabin_class}');
                    params.set('BRAND', 'CX');
                    params.set('ADULT', '{adults}');
                    params.set('CHILD', '0');
                    params.set('FLEXIBLEDATE', 'false');
                    params.set('ORIGIN[1]', '{origin}');
                    params.set('DESTINATION[1]', '{destination}');
                    params.set('DEPARTUREDATE[1]', '{date}');
                    params.set('LOGINURL', 'https://www.cathaypacific.com/cx/' + lang.el + '_' + lang.ec + '/sign-in/campaigns/miles-flight.html?loginreferrer=https%3A%2F%2Fwww.cathaypacific.com%2Fcx%2F' + lang.el + '_' + lang.ec + '%2Fbook-a-trip%2Fredeem-flights%2Fredeem-flight-awards.html%3Fauto_submit%3Dtrue%26recent_search%3Dow%26vs%3D2');
                    target.search = params.toString();
                    return target.href;
                }}
            """)
            
            # Visit search API
            await self.page.goto(search_url, wait_until="domcontentloaded", timeout=60000)
            
            # Wait for page to load
            await asyncio.sleep(5)
            
            # Check if redirected to results page
            current_url = self.page.url
            if "availability" in current_url:
                # Parse results page
                flights = await self._parse_availability_results()
                return flights
            elif "redeem-flight-awards" in current_url:
                # Possibly no flights found
                logger.info("No available award tickets found")
                return []
            else:
                logger.warning(f"Unexpected page: {current_url}")
                return []
            
        except Exception as e:
            logger.error(f"API search failed: {e}")
            return []

    async def _parse_availability_results(self) -> List[Dict]:
        """Parse availability search results page - based on JavaScript version parsing logic"""
        
        flights = []
        
        try:
            # Wait for page to load completely
            await asyncio.sleep(5)
            
            # Extract pageBom data from page JavaScript variables
            flight_data = await self.page.evaluate("""
                () => {
                    try {
                        // Find pageBom data, just like JavaScript version
                        let pageBom = null;
                        
                        // Try to get from global variables
                        if (window.pageBom) {
                            pageBom = window.pageBom;
                        } else if (window.modelObject) {
                            pageBom = { modelObject: window.modelObject };
                        }
                        
                        // If not found, try to parse from page scripts
                        if (!pageBom) {
                            const scripts = document.querySelectorAll('script');
                            for (const script of scripts) {
                                const scriptContent = script.textContent || script.innerHTML;
                                
                                // Find pageBom definition
                                const pageBomMatch = scriptContent.match(/pageBom\\s*=\\s*({.*?});/s);
                                if (pageBomMatch) {
                                    try {
                                        pageBom = JSON.parse(pageBomMatch[1]);
                                        break;
                                    } catch (e) {
                                        console.warn('Failed to parse pageBom JSON:', e);
                                    }
                                }
                                
                                // Find modelObject definition
                                const modelObjectMatch = scriptContent.match(/modelObject\\s*=\\s*({.*?});/s);
                                if (modelObjectMatch) {
                                    try {
                                        const modelObject = JSON.parse(modelObjectMatch[1]);
                                        pageBom = { modelObject: modelObject };
                                        break;
                                    } catch (e) {
                                        console.warn('Failed to parse modelObject JSON:', e);
                                    }
                                }
                            }
                        }
                        
                        if (!pageBom || !pageBom.modelObject) {
                            console.log('pageBom or modelObject not found');
                            return [];
                        }
                        
                        // Check for errors
                        if (pageBom.modelObject.isContainingErrors) {
                            console.log('API returned error:', pageBom.modelObject.messages);
                            return [];
                        }
                        
                        // Extract flight data following JavaScript version logic
                        const flightsList = pageBom.modelObject?.availabilities?.upsell?.bounds?.[0]?.flights;
                        
                        if (!flightsList || !Array.isArray(flightsList)) {
                            console.log('Flight list not found');
                            return [];
                        }
                        
                        const flights = [];
                        
                        flightsList.forEach((flight, index) => {
                            try {
                                const flightInfo = {};
                                
                                // Extract basic flight information
                                if (flight.segments && flight.segments[0]) {
                                    const segment = flight.segments[0];
                                    
                                    // Flight number
                                    flightInfo.flight_number = segment.flightIdentifier?.marketingAirline + segment.flightIdentifier?.flightNumber;
                                    
                                    // Time
                                    flightInfo.departure_time = segment.flightIdentifier?.originDate;
                                    flightInfo.arrival_time = segment.destinationDate;
                                    
                                    // Airports
                                    flightInfo.origin = segment.originLocation;
                                    flightInfo.destination = segment.destinationLocation;
                                    
                                    // Flight duration
                                    flightInfo.duration = flight.duration;
                                    
                                    // Cabin availability
                                    const availability = {};
                                    if (segment.cabins) {
                                        // First Class
                                        if (segment.cabins.F?.status) {
                                            availability['F'] = {
                                                available: parseInt(segment.cabins.F.status) > 0,
                                                seats: segment.cabins.F.status,
                                                text: `F ${segment.cabins.F.status}`
                                            };
                                        }
                                        
                                        // Business Class
                                        if (segment.cabins.B?.status) {
                                            availability['J'] = {
                                                available: parseInt(segment.cabins.B.status) > 0,
                                                seats: segment.cabins.B.status,
                                                text: `J ${segment.cabins.B.status}`
                                            };
                                        }
                                        
                                        // Premium Economy
                                        if (segment.cabins.N?.status) {
                                            availability['P'] = {
                                                available: parseInt(segment.cabins.N.status) > 0,
                                                seats: segment.cabins.N.status,
                                                text: `PY ${segment.cabins.N.status}`
                                            };
                                        }
                                        
                                        // Economy
                                        let economySeats = 0;
                                        if (segment.cabins.E?.status) economySeats += parseInt(segment.cabins.E.status);
                                        if (segment.cabins.R?.status) economySeats += parseInt(segment.cabins.R.status);
                                        
                                        if (economySeats > 0) {
                                            availability['Y'] = {
                                                available: true,
                                                seats: economySeats,
                                                text: `Y ${economySeats}`
                                            };
                                        }
                                    }
                                    
                                    flightInfo.availability = availability;
                                }
                                
                                if (flightInfo.flight_number) {
                                    flights.push(flightInfo);
                                }
                                
                            } catch (e) {
                                console.warn('Failed to parse individual flight:', e, flight);
                            }
                        });
                        
                        console.log(`Parsed ${flights.length} flights`);
                        return flights;
                        
                    } catch (e) {
                        console.error('Failed to parse flight data:', e);
                        return [];
                    }
                }
            """)
            
            if flight_data and len(flight_data) > 0:
                flights = flight_data
                logger.info(f"Successfully parsed {len(flights)} flights")
            else:
                logger.info("No available flights found or flight data structure has changed")
            
            return flights
            
        except Exception as e:
            logger.error(f"Failed to parse availability results: {e}")
            return []

    async def _extract_flights_from_page_source(self) -> List[Dict]:
        """Extract flight information from page source (backup method)"""
        
        try:
            # Get page content
            page_content = await self.page.content()
            
            # Look for flights data in JavaScript
            flight_pattern = r'var flights = (\[.*?\]);'
            match = re.search(flight_pattern, page_content, re.DOTALL)
            
            if match:
                flights_json = match.group(1)
                flights_data = json.loads(flights_json)
                
                parsed_flights = []
                for flight in flights_data:
                    if isinstance(flight, dict):
                        parsed_flight = {
                            "flight_number": flight.get("flightNumber", ""),
                            "departure_time": flight.get("departureTime", ""),
                            "arrival_time": flight.get("arrivalTime", ""),
                            "origin": flight.get("origin", ""),
                            "destination": flight.get("destination", ""),
                            "duration": flight.get("duration", ""),
                            "availability": flight.get("availability", {})
                        }
                        parsed_flights.append(parsed_flight)
                
                return parsed_flights
            
        except Exception as e:
            logger.error(f"Failed to extract flights from page source: {e}")
        
        return []

    async def get_airports(self, airport_type: str = "origin") -> List[Dict]:
        """Get airport list"""
        
        try:
            # Visit search page
            await self.page.goto("https://www.cathaypacific.com/cx/en_HK/book-a-trip/redeem-flights/redeem-flight-awards.html",
                                wait_until="domcontentloaded", timeout=30000)
            
            await asyncio.sleep(3)
            
            # Click airport input field to trigger dropdown list
            if airport_type == "origin":
                input_selector = 'input[name*="origin"], input[placeholder*="From"]'
            else:
                input_selector = 'input[name*="destination"], input[placeholder*="To"]'
            
            airport_input = self.page.locator(input_selector).first
            if await airport_input.count() > 0:
                await airport_input.click()
                await airport_input.fill("A")  # Input letter to trigger search
                await asyncio.sleep(2)
                
                # Get dropdown options
                options = await self.page.locator('.dropdown-option, .airport-option, option').all()
                airports = []
                
                for option in options:
                    text = await option.inner_text()
                    value = await option.get_attribute('value') or text
                    
                    if text and len(text) > 2:  # Filter valid options
                        airports.append({
                            "code": value.split('(')[-1].replace(')', '') if '(' in value else value,
                            "name": text,
                            "value": value
                        })
                
                return airports[:50]  # Limit quantity
            
        except Exception as e:
            logger.error(f"Failed to get airport list: {e}")
        
        return []


# Global client instance
_client: Optional[CathayPlaywrightClient] = None

async def get_client() -> CathayPlaywrightClient:
    """Get global client instance"""
    global _client
    if _client is None:
        _client = CathayPlaywrightClient()
        await _client.init_browser()
    return _client

@mcp.tool()
async def cathay_login_check() -> str:
    """Check Cathay Pacific website login status, opens browser for login if not logged in"""
    client = await get_client()
    result = await client.check_login_status()
    return json.dumps(result, indent=2, ensure_ascii=False)

@mcp.tool()
async def cathay_search_awards(
    origin: str,
    destination: str, 
    start_date: str,
    days: int = 10,
    cabin_class: str = "Y",
    adults: int = 1
) -> str:
    """Search Cathay Pacific award flights using browser automation
    
    Args:
        origin: Origin airport 3-letter code, e.g. HKG
        destination: Destination airport 3-letter code, e.g. NRT
        start_date: Start search date, format YYYYMMDD
        days: Number of days to search, default 10 days
        cabin_class: Cabin class: Y(Economy), P(Premium Economy), J(Business), F(First)
        adults: Number of adult passengers
    """
    # Validate date format
    try:
        datetime.strptime(start_date, "%Y%m%d")
    except ValueError:
        return "Error: Date format must be YYYYMMDD"
    
    client = await get_client()
    result = await client.search_award_flights(
        origin=origin.upper(),
        destination=destination.upper(),
        start_date=start_date,
        days=days,
        cabin_class=cabin_class,
        adults=adults
    )
    
    return json.dumps(result, indent=2, ensure_ascii=False)

@mcp.tool()
async def cathay_get_airports(airport_type: str = "origin") -> str:
    """Get list of airports supported by Cathay Pacific through browser
    
    Args:
        airport_type: Airport type: origin(departure) or destination(arrival)
    """
    client = await get_client()
    airports = await client.get_airports(airport_type)
    
    result = {
        "airport_type": airport_type,
        "total_airports": len(airports),
        "airports": airports
    }
    
    return json.dumps(result, indent=2, ensure_ascii=False)

if __name__ == "__main__":
    # Initialize and run the server
    mcp.run(transport='stdio')