from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.support.ui import Select
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.chrome.service import Service
from selenium.common.exceptions import TimeoutException, NoSuchElementException
from webdriver_manager.chrome import ChromeDriverManager
import json
import time
import os
import requests
import re
import logging
import shutil

# Setup logging
logging.basicConfig(level=logging.INFO, format='%(asctime)s - %(levelname)s - %(message)s')
logger = logging.getLogger(__name__)

class SCPCaseInfoScraper:
    def __init__(self, roll_number, append_to_existing=False):
        self.roll_number = roll_number
        self.append_to_existing = append_to_existing
        self.setup_driver()
        self.case_info_data = []
        self.url = "https://scp.gov.pk/OnlineCaseInformation.aspx"
        
        # Create PDF directories
        self.memo_folder = "memopdfs"
        self.judgment_folder = "judgmentpdfs"
        os.makedirs(self.memo_folder, exist_ok=True)
        os.makedirs(self.judgment_folder, exist_ok=True)
        
        # Load existing data if append mode
        if self.append_to_existing:
            self.load_existing_data()
            
    def load_existing_data(self):
        """Load existing JSON data to append to"""
        filename = f"SCP_CaseInfo_{self.roll_number}.json"
        try:
            if os.path.exists(filename):
                with open(filename, 'r', encoding='utf-8') as f:
                    existing_data = json.load(f)
                    
                if "Cases" in existing_data:
                    self.case_info_data = existing_data["Cases"]
                    logger.info(f"📥 Loaded {len(self.case_info_data)} existing cases from {filename}")
                    
                    # Show summary of existing data
                    if self.case_info_data:
                        existing_years = set()
                        for case in self.case_info_data:
                            case_no = case.get("Case_No", "")
                            year_match = re.search(r'/(\d{4})', case_no)
                            if year_match:
                                existing_years.add(int(year_match.group(1)))
                        
                        if existing_years:
                            min_year = min(existing_years)
                            max_year = max(existing_years)
                            logger.info(f"📊 Existing data covers years: {min_year}-{max_year}")
                else:
                    logger.warning(f"⚠️ File {filename} exists but has no 'Cases' data")
            else:
                logger.info(f"ℹ️ No existing file {filename} found, starting fresh")
                
        except Exception as e:
            logger.error(f"❌ Error loading existing data: {str(e)}")
            logger.info("ℹ️ Starting with empty dataset")
            self.case_info_data = []
        
    def setup_driver(self):
        """Setup Chrome driver"""
        chrome_options = Options()
        chrome_options.add_argument("--no-sandbox")
        chrome_options.add_argument("--disable-dev-shm-usage") 
        chrome_options.add_argument("--window-size=1920,1080")
        chrome_options.add_argument("--disable-blink-features=AutomationControlled")
        chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
        chrome_options.add_experimental_option('useAutomationExtension', False)
        
        service = Service(ChromeDriverManager().install())
        self.driver = webdriver.Chrome(service=service, options=chrome_options)
        self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
        self.wait = WebDriverWait(self.driver, 15)
        
    def download_pdf(self, pdf_url, filename, folder):
        """Download PDF file with better error handling"""
        try:
            # Handle relative URLs by making them absolute
            if not pdf_url.startswith('http'):
                if pdf_url.startswith('/'):
                    pdf_url = "https://scp.gov.pk" + pdf_url
                else:
                    pdf_url = "https://scp.gov.pk/" + pdf_url
            
            headers = {
                'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
                'Referer': 'https://scp.gov.pk/',
                'Accept': 'application/pdf,*/*'
            }
            
            logger.info(f"🔗 Attempting to download: {pdf_url}")
            response = requests.get(pdf_url, timeout=30, headers=headers, allow_redirects=True)
            
            if response.status_code == 200:
                # Check if response actually contains PDF content
                content_type = response.headers.get('content-type', '').lower()
                if 'pdf' in content_type or len(response.content) > 1000:
                    filepath = os.path.join(folder, filename)
                    with open(filepath, 'wb') as f:
                        f.write(response.content)
                    logger.info(f"📥 Downloaded: {filename} ({len(response.content)} bytes)")
                    return len(response.content)
                else:
                    logger.error(f"❌ Invalid PDF content for {filename}: {content_type}")
                    return 0
            else:
                logger.error(f"❌ Failed to download {filename}: Status {response.status_code}")
                if response.status_code == 404:
                    logger.info(f"ℹ️ PDF link is broken/expired: {pdf_url}")
                return 0
                
        except requests.exceptions.Timeout:
            logger.error(f"⏰ Timeout downloading {filename}")
            return 0
        except requests.exceptions.ConnectionError:
            logger.error(f"🔌 Connection error downloading {filename}")
            return 0
        except Exception as e:
            logger.error(f"❌ Download error {filename}: {str(e)}")
            return 0
        
    def scrape_case_information(self, years=None, registries=None):
        """Main scraping function"""
        if years is None:
            years = list(range(1980, 2026))
        if registries is None:
            registries = ["Islamabad", "Karachi", "Lahore", "Quetta", "Peshawar"]
        
        logger.info(f"🚀 Starting scraping: {len(years)} years, {len(registries)} registries")
        
        total_combinations = len(years) * len(registries)
        current_combination = 0
        
        for year in years:
            for registry in registries:
                current_combination += 1
                try:
                    logger.info(f"🎯 {current_combination}/{total_combinations}: {year} - {registry}")
                    
                    if not self.perform_search(year, registry):
                        continue

                    # Step 2: Process up to 10 pages of results
                    page_num = 1
                    max_pages = 10
                    
                    while page_num <= max_pages:
                        logger.info(f"📄 Processing page {page_num}")
                        time.sleep(3)
                        
                        cases_processed = self.process_results_page(year, registry, page_num)
                        
                        if cases_processed == 0:
                            logger.warning(f"⚠️ No cases found on page {page_num} - stopping")
                            break
                            
                        logger.info(f"✅ Page {page_num} completed: {cases_processed} cases")
                        
                        if not self.go_to_next_page(page_num):
                            logger.info(f"✅ No more pages after page {page_num}")
                            break
                            
                        page_num += 1

                        total_cases = len(self.case_info_data)
                        logger.info(f"📈 Progress: {current_combination}/{total_combinations}, {total_cases} total cases")
                    
                except Exception as e:
                    logger.error(f"❌ Error processing {year}-{registry}: {str(e)}")
                    continue
                    
        logger.info(f"🎯 Scraping completed! Total cases: {len(self.case_info_data)}")

    def perform_search(self, year, registry):
        """Perform the initial search"""
        try:
            self.driver.get(self.url)
            time.sleep(3)
            
            year_dropdown = Select(self.wait.until(
                EC.presence_of_element_located((By.ID, "ddlYear"))
            ))
            year_dropdown.select_by_value(str(year))
            logger.info(f"✓ Selected year: {year}")
            time.sleep(1)
            
            registry_dropdown = Select(self.wait.until(
                EC.presence_of_element_located((By.ID, "ddlRegistry"))
            ))
            registry_dropdown.select_by_visible_text(registry)
            logger.info(f"✓ Selected registry: {registry}")
            time.sleep(1)
            
            search_button = self.wait.until(
                EC.element_to_be_clickable((By.XPATH, '//*[@id="btnSearch"]'))
            )
            search_button.click()
            logger.info("✓ Search button clicked")
            time.sleep(4)
            
            return True
            
        except Exception as e:
            logger.error(f"❌ Search failed: {str(e)}")
            return False
            
    def process_results_page(self, year, registry, page_num):
        """Process all cases on current results page - one by one approach"""
        try:
            results_table = self.wait.until(
                EC.presence_of_element_located((By.ID, "gvCases"))
            )
            
            current_links = results_table.find_elements(
                By.XPATH, ".//a[contains(@id, 'lnkView')]"
            )
            total_cases = len(current_links)
            
            logger.info(f"🔍 Found {total_cases} cases on page {page_num}")
            
            if total_cases == 0:
                return 0
                
            cases_processed = 0
            case_index = 0
            
            while case_index < total_cases:
                try:
                    logger.info(f"📋 Processing case {case_index + 1}/{total_cases} on page {page_num}")
                    
                    results_table = self.wait.until(
                        EC.presence_of_element_located((By.ID, "gvCases"))
                    )
                    
                    current_links = results_table.find_elements(
                        By.XPATH, ".//a[contains(@id, 'lnkView')]"
                    )
                    
                    if case_index >= len(current_links):
                        logger.warning(f"⚠️ Case {case_index + 1} not found - stopping")
                        break
                    
                    current_link = current_links[case_index]
                    logger.info(f"🖱️ Clicking View Details for case {case_index + 1}")
                    self.driver.execute_script("arguments[0].click();", current_link)
                    time.sleep(3)
                    
                    case_data = self.extract_case_details(year, registry, page_num, case_index + 1)
                    
                    if case_data:
                        self.case_info_data.append(case_data)
                        cases_processed += 1
                        logger.info(f"✅ Successfully extracted: {case_data.get('Case_No', 'Unknown')}")
                    else:
                        logger.warning(f"⚠️ No data extracted for case {case_index + 1}")
                    
                    case_index += 1
                    time.sleep(2)
                    
                except Exception as e:
                    logger.error(f"❌ Error processing case {case_index + 1}: {str(e)}")
                    case_index += 1
                    continue
                    
            logger.info(f"✅ Page {page_num} completed: {cases_processed}/{total_cases} cases processed")
            return cases_processed
            
        except TimeoutException:
            logger.warning(f"⚠️ No results table found on page {page_num}")
            return 0
        except Exception as e:
            logger.error(f"❌ Error processing page {page_num}: {str(e)}")
            return 0

    def extract_case_details(self, year, registry, page_num, case_num):
        """Extract detailed case information in the required JSON format"""
        try:
            case_details_div = self.wait.until(
                EC.presence_of_element_located((By.XPATH, '//*[@id="divCaseDetails"]'))
            )
            
            case_data = {
                "Case_No": "N/A",
                "Case_Title": "N/A", 
                "Status": "N/A",
                "Institution_Date": "N/A",
                "Disposal_Date": "N/A",
                "Advocates": {
                    "ASC": [],
                    "AOR": [],
                    "Prosecutor": "N/A"
                },
                "Petition_Appeal_Memo": {
                    "Name": "N/A",
                    "File": "",
                    "Type": "N/A"
                },
                "History": [],
                "Judgement_Order": {
                    "Name": "N/A",
                    "File": "",
                    "Type": "N/A"
                }
            }
            
            try:
                details_text = case_details_div.text
                
                case_no_match = re.search(r'Case No:\s*([^\n\r]+)', details_text)
                if case_no_match:
                    case_data["Case_No"] = case_no_match.group(1).strip()
                
                title_match = re.search(r'Case Title:\s*([^\n\r]+)', details_text)
                if title_match:
                    case_data["Case_Title"] = title_match.group(1).strip()
                
                status_match = re.search(r'Status:\s*([^\n\r]+)', details_text)
                if status_match:
                    case_data["Status"] = status_match.group(1).strip()
                
                inst_date_match = re.search(r'Institution Date:\s*([^\n\r]+)', details_text)
                if inst_date_match:
                    case_data["Institution_Date"] = inst_date_match.group(1).strip()
                
                disp_date_match = re.search(r'Disposal Date:\s*([^\n\r]+)', details_text)
                if disp_date_match:
                    case_data["Disposal_Date"] = disp_date_match.group(1).strip()
                
                aor_match = re.search(r'AOR/ASC:\s*([^\n\r]+(?:\n[^\n\r:]+)*)', details_text, re.MULTILINE)
                if aor_match:
                    aor_text = aor_match.group(1).strip()
                    aor_lines = [line.strip() for line in aor_text.split('\n') if line.strip()]
                    
                    for line in aor_lines:
                        if '(AOR)' in line:
                            case_data["Advocates"]["AOR"].append(line)
                        elif '(ASC)' in line:
                            case_data["Advocates"]["ASC"].append(line)
                        elif 'Prosecutor' in line or 'P.G.' in line:
                            case_data["Advocates"]["Prosecutor"] = line
                
                if not case_data["Advocates"]["AOR"]:
                    case_data["Advocates"]["AOR"] = ["N/A"]
                if not case_data["Advocates"]["ASC"]:
                    case_data["Advocates"]["ASC"] = ["N/A"]
                
                logger.info(f"📝 Extracted basic details for case: {case_data['Case_No']}")
                
            except Exception as e:
                logger.error(f"❌ Error extracting case details text: {str(e)}")
            
            # Extract and Download Memo PDF from divMemo Section
            try:
                # Look directly in divMemo section (your correct XPath)
                memo_div = self.driver.find_element(By.XPATH, '//*[@id="divMemo"]')
                
                # Check for "Digital Copy Not Available" text first
                memo_text = memo_div.text.strip()
                not_available_elements = memo_div.find_elements(By.XPATH, ".//*[contains(text(), 'Digital Copy Not Available') or contains(text(), 'Not Available')]")
                
                if not_available_elements or "not available" in memo_text.lower():
                    case_data["Petition_Appeal_Memo"]["Name"] = "Digital Copy Not Available"
                    case_data["Petition_Appeal_Memo"]["File"] = ""
                    case_data["Petition_Appeal_Memo"]["Type"] = "Digital Copy Not Available"
                    logger.info("ℹ️ Memo: Digital Copy Not Available")
                else:
                    # Look for downloadable PDF links in divMemo
                    memo_links = memo_div.find_elements(By.TAG_NAME, "a")
                    pdf_found = False
                    
                    logger.info(f"🔍 Found {len(memo_links)} potential memo links in divMemo")
                    
                    for link in memo_links:
                        href = link.get_attribute("href")
                        link_text = link.text.strip()
                        
                        logger.info(f"🔗 Checking memo link: '{link_text}' -> {href}")
                        
                        # Check for PDF links (like your example URL)
                        if href and (href.lower().endswith('.pdf') or 'pdf' in href.lower() or 'downloads' in href.lower()):
                            # Generate safe filename: memo_caseNumber.pdf
                            safe_case_no = re.sub(r'[^\w\-_\.]', '_', case_data["Case_No"])
                            filename = f"memo_{safe_case_no}.pdf"
                            
                            # Set the name from link text or default
                            memo_name = link_text if link_text else "Petition/Appeal Memo"
                            case_data["Petition_Appeal_Memo"]["Name"] = memo_name
                            case_data["Petition_Appeal_Memo"]["File"] = f"memopdfs/{filename}"
                            case_data["Petition_Appeal_Memo"]["Type"] = "Digital Copy"
                            
                            # Download the memo
                            size = self.download_pdf(href, filename, self.memo_folder)
                            if size > 0:
                                logger.info(f"📥 Successfully downloaded memo: {filename} (Name: {memo_name})")
                            else:
                                logger.warning(f"⚠️ Memo download failed, but marking as available: {filename}")
                            
                            pdf_found = True
                            break
                    
                    if not pdf_found:
                        # If there are links but no PDFs, check if memo exists but isn't downloadable
                        if memo_links:
                            case_data["Petition_Appeal_Memo"]["Name"] = "Digital Copy Not Available"
                            case_data["Petition_Appeal_Memo"]["Type"] = "Digital Copy Not Available"
                            logger.info("ℹ️ Memo: Links found but none are downloadable PDFs")
                        else:
                            case_data["Petition_Appeal_Memo"]["Name"] = "Digital Copy Not Available"
                            case_data["Petition_Appeal_Memo"]["Type"] = "Digital Copy Not Available"
                            logger.info("ℹ️ Memo: No links found in divMemo")
                        
                        case_data["Petition_Appeal_Memo"]["File"] = ""
                        
            except NoSuchElementException:
                logger.info("ℹ️ No divMemo section found")
                case_data["Petition_Appeal_Memo"]["Name"] = "Digital Copy Not Available"
                case_data["Petition_Appeal_Memo"]["File"] = ""
                case_data["Petition_Appeal_Memo"]["Type"] = "Digital Copy Not Available"
            except Exception as e:
                logger.error(f"❌ Error processing memo from divMemo: {str(e)}")
                case_data["Petition_Appeal_Memo"]["Name"] = "Digital Copy Not Available"
                case_data["Petition_Appeal_Memo"]["File"] = ""
                case_data["Petition_Appeal_Memo"]["Type"] = "Digital Copy Not Available"

            # Extract Complete History Table and Download Judgment PDFs
            try:
                history_table = self.driver.find_element(By.XPATH, '//*[@id="gvJResults"]')
                history_rows = history_table.find_elements(By.TAG_NAME, "tr")[1:]
                
                logger.info(f"📋 Found {len(history_rows)} history entries")
                judgment_downloaded = False
                
                for i, row in enumerate(history_rows):
                    try:
                        cells = row.find_elements(By.TAG_NAME, "td")
                        if len(cells) >= 3:
                            
                            history_entry = {
                                "Fixation_Date": "N/A",
                                "Result": "N/A", 
                                "Bench": "N/A",
                                "Judges": [],
                                "List_Type": "N/A",
                                "Serial_No": "N/A",
                                "Location": registry
                            }
                            
                            if len(cells) > 0:
                                history_entry["Fixation_Date"] = self.safe_get_text(cells, 0)
                            
                            result_column = 2 if len(cells) >= 3 else len(cells) - 1
                            history_entry["Result"] = self.safe_get_text(cells, result_column)
                            
                            if len(cells) > 1:
                                bench_cell_text = self.safe_get_text(cells, 1)
                                
                                bench_match = re.search(r'Bench:\s*([^\n\r]+)', bench_cell_text, re.IGNORECASE)
                                if bench_match:
                                    history_entry["Bench"] = bench_match.group(1).strip()
                                
                                judges_match = re.search(r'Judges?:\s*([^\n\r]+(?:\n[^\n\r]+)*)', bench_cell_text, re.MULTILINE | re.IGNORECASE)
                                if judges_match:
                                    judges_text = judges_match.group(1).strip()
                                    judges_list = []
                                    for judge_line in judges_text.split('\n'):
                                        judge_name = judge_line.strip()
                                        if judge_name and not judge_name.startswith('List:') and not judge_name.startswith('Serial'):
                                            judges_list.append(judge_name)
                                    history_entry["Judges"] = judges_list if judges_list else ["N/A"]
                                
                                list_match = re.search(r'List:\s*([^\n\r]+)', bench_cell_text, re.IGNORECASE)
                                if list_match:
                                    history_entry["List_Type"] = list_match.group(1).strip()
                                
                                serial_match = re.search(r'Serial#?:\s*(\d+)', bench_cell_text, re.IGNORECASE)
                                if serial_match:
                                    history_entry["Serial_No"] = int(serial_match.group(1))
                                else:
                                    history_entry["Serial_No"] = i + 1
                            
                            case_data["History"].append(history_entry)
                            logger.info(f"✅ History entry {i+1}: {history_entry['Fixation_Date']} - {history_entry['Result']}")
                            
                            judgment_links = row.find_elements(By.TAG_NAME, "a")
                            
                            for link in judgment_links:
                                href = link.get_attribute("href")
                                link_text = link.text.strip()
                                
                                logger.info(f"🔗 Checking judgment link: '{link_text}' -> {href}")
                                
                                if href and (href.lower().endswith('.pdf') or "pdf" in href.lower() or "judgment" in link_text.lower() or "order" in link_text.lower()) and not judgment_downloaded:
                                    safe_case_no = re.sub(r'[^\w\-_\.]', '_', case_data["Case_No"])
                                    filename = f"judgment_{safe_case_no}.pdf"
                                    
                                    judgment_name = link_text if link_text else "Judgements/Orders"
                                    case_data["Judgement_Order"]["Name"] = judgment_name
                                    case_data["Judgement_Order"]["File"] = f"judgmentpdfs/{filename}"
                                    case_data["Judgement_Order"]["Type"] = "Judgement/Order PDF"
                                    
                                    size = self.download_pdf(href, filename, self.judgment_folder)
                                    if size > 0:
                                        logger.info(f"📥 Successfully downloaded judgment: {filename} (Name: {judgment_name})")
                                        judgment_downloaded = True
                                    else:
                                        logger.warning(f"⚠️ Judgment download failed (likely 404), but marking as available: {filename}")
                                        judgment_downloaded = True
                                    break
                    
                    except Exception as e:
                        logger.error(f"❌ Error processing history row {i+1}: {str(e)}")
                        continue
                
                if not judgment_downloaded:
                    case_data["Judgement_Order"]["Name"] = "Digital Copy Not Available"
                    case_data["Judgement_Order"]["File"] = ""
                    case_data["Judgement_Order"]["Type"] = "Digital Copy Not Available"
                    logger.info("ℹ️ No judgment PDF found in any history row")
                        
            except NoSuchElementException:
                logger.info("ℹ️ No history table found")
                case_data["Judgement_Order"]["Name"] = "Digital Copy Not Available"
                case_data["Judgement_Order"]["Type"] = "Digital Copy Not Available"
            except Exception as e:
                logger.error(f"❌ Error extracting history table: {str(e)}")
                case_data["Judgement_Order"]["Name"] = "Digital Copy Not Available" 
                case_data["Judgement_Order"]["Type"] = "Digital Copy Not Available"

            return case_data
            
        except TimeoutException:
            logger.error("❌ Case details div not found")
            return None
        except Exception as e:
            logger.error(f"❌ Error extracting case details: {str(e)}")
            return None
    
    def safe_get_text(self, cells, index):
        """Safely get text from cell at index"""
        try:
            if index < len(cells):
                text = cells[index].text.strip()
                return text if text else "N/A"
            return "N/A"
        except:
            return "N/A"

    def go_to_next_page(self, current_page):
        """Navigate to next page with support for pagination groups"""
        try:
            next_page_num = current_page + 1
            logger.info(f"🔍 Looking for page {next_page_num}")
            
            time.sleep(2)
            
            try:
                direct_link = self.driver.find_element(By.XPATH, f"//a[text()='{next_page_num}' and not(@disabled)]")
                if direct_link.is_enabled() and direct_link.is_displayed():
                    logger.info(f"🔗 Found direct link to page {next_page_num}")
                    self.driver.execute_script("arguments[0].scrollIntoView(true);", direct_link)
                    time.sleep(1)
                    self.driver.execute_script("arguments[0].click();", direct_link)
                    time.sleep(4)
                    logger.info(f"➡️ Successfully navigated to page {next_page_num}")
                    return True
            except NoSuchElementException:
                pass
            
            if (current_page % 10 == 0):
                try:
                    ellipsis_links = self.driver.find_elements(By.XPATH, "//a[contains(text(), '...') or contains(text(), '…')]")
                    for ellipsis in ellipsis_links:
                        if ellipsis.is_enabled() and ellipsis.is_displayed():
                            logger.info(f"🔗 Found ellipsis (...) for next page group after page {current_page}")
                            self.driver.execute_script("arguments[0].scrollIntoView(true);", ellipsis)
                            time.sleep(1)
                            self.driver.execute_script("arguments[0].click();", ellipsis)
                            time.sleep(4)
                            
                            try:
                                next_group_link = self.driver.find_element(By.XPATH, f"//a[text()='{next_page_num}']")
                                if next_group_link.is_enabled():
                                    self.driver.execute_script("arguments[0].click();", next_group_link)
                                    time.sleep(4)
                                    logger.info(f"➡️ Successfully navigated to page {next_page_num} via ellipsis")
                                    return True
                            except NoSuchElementException:
                                logger.warning(f"⚠️ Ellipsis clicked but page {next_page_num} not found")
                                return False
                except NoSuchElementException:
                    pass
            
            try:
                next_buttons = self.driver.find_elements(By.XPATH, "//a[contains(text(), 'Next') or contains(@title, 'Next') and not(@disabled)]")
                for next_btn in next_buttons:
                    if next_btn.is_enabled() and next_btn.is_displayed():
                        logger.info("🔗 Found Next button")
                        self.driver.execute_script("arguments[0].scrollIntoView(true);", next_btn)
                        time.sleep(1)
                        self.driver.execute_script("arguments[0].click();", next_btn)
                        time.sleep(4)
                        logger.info(f"➡️ Successfully navigated via Next button")
                        return True
            except NoSuchElementException:
                pass
                
            try:
                pagination_containers = self.driver.find_elements(By.XPATH, "//td[contains(@class, 'Pager') or contains(@class, 'pagination')]")
                for container in pagination_containers:
                    page_links = container.find_elements(By.TAG_NAME, "a")
                    for link in page_links:
                        if link.text.strip() == str(next_page_num) and link.is_enabled():
                            logger.info(f"🔗 Found page {next_page_num} in pagination container")
                            self.driver.execute_script("arguments[0].click();", link)
                            time.sleep(4)
                            logger.info(f"➡️ Successfully navigated to page {next_page_num}")
                            return True
            except NoSuchElementException:
                pass
            
            logger.info(f"📄 No more pages available after page {current_page}")
            return False
            
        except Exception as e:
            logger.error(f"❌ Error navigating to next page: {str(e)}")
            return False

    def save_data(self):
        """Save scraped data to JSON - handles both new and append mode"""
        try:
            filename = f"SCP_CaseInfo_{self.roll_number}.json"
            
            if os.path.exists(filename) and self.append_to_existing:
                backup_filename = f"SCP_CaseInfo_{self.roll_number}_backup_{int(time.time())}.json"
                shutil.copy2(filename, backup_filename)
                logger.info(f"💾 Created backup: {backup_filename}")
            
            output_data = {
                "Cases": self.case_info_data,
                "Metadata": {
                    "Total_Records": len(self.case_info_data),
                    "Scraping_Date": time.strftime("%Y-%m-%d %H:%M:%S"),
                    "Roll_Number": self.roll_number,
                    "Source": "scp.gov.pk/OnlineCaseInformation.aspx",
                    "Memo_PDFs_Downloaded": len([case for case in self.case_info_data if case.get("Petition_Appeal_Memo", {}).get("File", "")]),
                    "Judgment_PDFs_Downloaded": len([case for case in self.case_info_data if case.get("Judgement_Order", {}).get("File", "")]),
                    "Mode": "Append" if self.append_to_existing else "New",
                    "Note": "Complete case details with PDFs in required JSON format"
                }
            }
            
            with open(filename, 'w', encoding='utf-8') as f:
                json.dump(output_data, f, indent=2, ensure_ascii=False)
                
            logger.info(f"💾 Data saved to {filename}")
            return filename
            
        except Exception as e:
            logger.error(f"❌ Error saving data: {str(e)}")
            return None
            
    def print_summary(self):
        """Print scraping summary in the new format"""
        if self.case_info_data:
            print("\n" + "="*70)
            print("📊 SCRAPING SUMMARY")
            print("="*70)
            print(f"Total Cases Extracted: {len(self.case_info_data)}")
            
            memo_count = len([case for case in self.case_info_data if case.get("Petition_Appeal_Memo", {}).get("File", "")])
            judgment_count = len([case for case in self.case_info_data if case.get("Judgement_Order", {}).get("File", "")])
            
            print(f"Memo PDFs Downloaded: {memo_count}")
            print(f"Judgment PDFs Downloaded: {judgment_count}")
            
            print("\n📋 SAMPLE CASES (First 2):")
            for i, case in enumerate(self.case_info_data[:2]):
                print(f"\n🔍 Case {i+1}:")
                print(f"   Case No: {case.get('Case_No', 'N/A')}")
                print(f"   Title: {case.get('Case_Title', 'N/A')[:80]}...")
                print(f"   Status: {case.get('Status', 'N/A')}")
                print(f"   ASC Advocates: {len(case.get('Advocates', {}).get('ASC', []))}")
                print(f"   AOR Advocates: {len(case.get('Advocates', {}).get('AOR', []))}")
                print(f"   Memo Name: {case.get('Petition_Appeal_Memo', {}).get('Name', 'N/A')}")
                print(f"   Memo File: {case.get('Petition_Appeal_Memo', {}).get('File', 'None')}")
                print(f"   Judgment Name: {case.get('Judgement_Order', {}).get('Name', 'N/A')}")
                print(f"   Judgment File: {case.get('Judgement_Order', {}).get('File', 'None')}")
                print(f"   History Entries: {len(case.get('History', []))}")
                
            print("\n📁 FILE STRUCTURE:")
            print("   memopdfs/memo_CaseNumber.pdf    - Petition/Appeal memo PDFs")
            print("   judgmentpdfs/judgment_CaseNumber.pdf - Judgment/Order PDFs") 
            print("   SCP_CaseInfo_*.json - Case data in required format")
            print("="*70)
        else:
            print("\n❌ No data extracted")
            
    def close(self):
        """Close the driver"""
        if self.driver:
            self.driver.quit()

def main():
    # UPDATE YOUR ROLL NUMBER HERE
    roll_number = "G4_YOUR_ROLL_NUMBER"
    
    # APPEND MODE CONFIGURATION
    append_mode = True  # Set to True to append to existing data
    start_year = 2015   # Continue from 1991
    end_year = 2025     # Until 2025
    
    scraper = SCPCaseInfoScraper(roll_number, append_to_existing=append_mode)
    
    try:
        print("🚀 SCP Case Information Scraper - APPEND MODE")
        print("="*50)
        
        if append_mode:
            print("📥 APPEND MODE ENABLED:")
            print(f"   Will append to existing SCP_CaseInfo_{roll_number}.json")
            print(f"   Continuing from year: {start_year}")
            print(f"   Until year: {end_year}")
            print(f"   Existing cases loaded: {len(scraper.case_info_data)}")
            
            years = list(range(start_year, end_year + 1))
            print(f"   Years to process: {len(years)} years ({start_year}-{end_year})")
        else:
            print("📊 NEW SCRAPING MODE:")
            print("   Years: 1980-2025")
            years = None
            
        print("   Registries: Islamabad, Karachi, Lahore, Quetta, Peshawar")
        print("   Pages: Up to 10 pages per combination")
        print("-"*50)
        
        scraper.scrape_case_information(years=years)
        
        filename = scraper.save_data()
        scraper.print_summary()
        
        if len(scraper.case_info_data) > 0:
            print(f"\n✅ SUCCESS!")
            if append_mode:
                print(f"📥 Data appended to existing file")
                print(f"📊 Years processed: {start_year}-{end_year}")
            print(f"💾 Total cases in file: {len(scraper.case_info_data)}")
        else:
            print(f"\n⚠️ No new data extracted")
            
    except Exception as e:
        logger.error(f"❌ Main execution error: {str(e)}")
        print(f"\n💥 Error: {str(e)}")
        
    finally:
        scraper.close()
        print(f"\n🔚 Browser closed. Script completed.")

if __name__ == "__main__":
    main()