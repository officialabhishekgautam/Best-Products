from selenium import webdriver
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from selenium.webdriver.chrome.options import Options
from bs4 import BeautifulSoup
import json
import os
import time
from datetime import datetime
import re

class NykaaShampooScraper:
    def __init__(self):
        self.base_url = 'https://www.nykaa.com'
        self.products = []
        self.driver = None
        self.skipped_count = 0
        
    def init_driver(self):
        """Initialize Selenium WebDriver"""
        chrome_options = Options()
        # chrome_options.add_argument('--headless')  # Uncomment for headless mode
        chrome_options.add_argument('--no-sandbox')
        chrome_options.add_argument('--disable-dev-shm-usage')
        chrome_options.add_argument('--disable-blink-features=AutomationControlled')
        chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
        chrome_options.add_experimental_option('useAutomationExtension', False)
        chrome_options.add_argument('user-agent=Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36')
        
        self.driver = webdriver.Chrome(options=chrome_options)
        self.driver.execute_script("Object.defineProperty(navigator, 'webdriver', {get: () => undefined})")
    
    def sanitize_folder_name(self, name):
        """Create a safe folder name from product title"""
        # Remove special characters and limit length
        safe_name = re.sub(r'[<>:"/\\|?*]', '', name)
        safe_name = re.sub(r'\s+', '-', safe_name.strip())
        # Limit to 100 characters
        return safe_name[:100]
        
    def get_product_links_from_page(self, page_num):
        """Extract product links from a listing page using Selenium"""
        url = f'{self.base_url}/hair-care/hair/shampoo/c/316?page_no={page_num}&sort=popularity&ptype=lst&id=316&root=nav_3&dir=desc&order=popularity'
        
        try:
            print(f"\n📄 Fetching page {page_num}...")
            self.driver.get(url)
            
            # Wait for products to load
            WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.CSS_SELECTOR, "a[href*='/p/']"))
            )
            
            # Scroll to load lazy images
            self.driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
            time.sleep(2)
            
            # Get page source and parse with BeautifulSoup
            soup = BeautifulSoup(self.driver.page_source, 'html.parser')
            
            # Find product links
            product_links = set()
            
            # Look for links that contain '/p/' and 'productId'
            for link in soup.find_all('a', href=True):
                href = link['href']
                if '/p/' in href and 'productId' in href:
                    # Extract full URL
                    if href.startswith('http'):
                        full_url = href
                    elif href.startswith('/'):
                        full_url = f"{self.base_url}{href}"
                    else:
                        full_url = f"{self.base_url}/{href}"
                    
                    # Clean URL - remove query params except productId
                    base_url_part = full_url.split('?')[0]
                    product_id_match = re.search(r'productId=(\d+)', full_url)
                    if product_id_match:
                        product_id = product_id_match.group(1)
                        clean_url = f"{base_url_part}?productId={product_id}"
                        product_links.add(clean_url)
            
            product_links_list = list(product_links)
            print(f"   Found {len(product_links_list)} product links on page {page_num}")
            return product_links_list
            
        except Exception as e:
            print(f"❌ Error fetching page {page_num}: {str(e)}")
            return []
    
    def scrape_product(self, url, output_dir):
        """Scrape individual product page with ingredients using Selenium"""
        try:
            print(f"  Scraping: {url}")
            self.driver.get(url)
            
            # Wait for product details to load
            WebDriverWait(self.driver, 15).until(
                EC.presence_of_element_located((By.TAG_NAME, "h1"))
            )
            time.sleep(2)
            
            # Try to click on Ingredients tab if it exists
            try:
                # Scroll to find ingredients section
                self.driver.execute_script("window.scrollTo(0, 800);")
                time.sleep(1)
                
                # Try different ways to click ingredients
                try:
                    ingredients_tab = WebDriverWait(self.driver, 5).until(
                        EC.element_to_be_clickable((By.XPATH, "//button[contains(text(), 'Ingredients')] | //div[contains(text(), 'Ingredients')] | //h2[contains(text(), 'Ingredients')]"))
                    )
                    self.driver.execute_script("arguments[0].click();", ingredients_tab)
                    time.sleep(1)
                except:
                    pass
            except:
                pass
            
            # Parse with BeautifulSoup
            soup = BeautifulSoup(self.driver.page_source, 'html.parser')
            
            # **EXTRACT INGREDIENTS FIRST - IF NOT FOUND, SKIP THIS PRODUCT**
            ingredients = self.extract_ingredients(soup)
            if not ingredients:
                print(f"    ⚠️  No ingredients found - SKIPPING this product")
                self.skipped_count += 1
                return None
            
            product = {
                'url': url,
                'product_id': self.extract_product_id(url),
                'scraped_at': datetime.now().isoformat(),
                'source': 'nykaa'
            }
            
            # Title
            title = soup.find('h1')
            if title:
                product['title'] = title.get_text(strip=True)
            
            # Brand
            brand = soup.select_one('a[href*="/brands/"]')
            if brand:
                product['brand'] = brand.get_text(strip=True)
            elif product.get('title'):
                product['brand'] = product['title'].split()[0]
            
            # Prices
            price_current = soup.select_one('span[class*="css-1jczs19"], span[class*="css-111z9ua"]')
            if price_current:
                product['current_price'] = self.clean_price(price_current.get_text())
            
            price_original = soup.select_one('span[class*="css-h3jufj"]')
            if price_original:
                product['original_price'] = self.clean_price(price_original.get_text())
            
            # Discount
            discount_text = soup.find(text=re.compile(r'\d+%\s*Off', re.IGNORECASE))
            if discount_text:
                discount_match = re.search(r'(\d+)%', discount_text)
                if discount_match:
                    product['discount_percentage'] = discount_match.group(1)
            
            # Rating & Reviews
            rating_elem = soup.find(text=re.compile(r'\d+\.\d+'))
            if rating_elem:
                rating_match = re.search(r'(\d+\.\d+)', rating_elem)
                if rating_match:
                    product['rating'] = rating_match.group(1)
            
            review_elem = soup.find(text=re.compile(r'\d+\s*ratings'))
            if review_elem:
                review_match = re.search(r'(\d+)', review_elem)
                if review_match:
                    product['review_count'] = review_match.group(1)
            
            # Images
            images = []
            for img in soup.select('img[src*="nykaa"]'):
                img_url = img.get('src')
                if img_url and ('product' in img_url.lower() or 'media' in img_url):
                    clean_url = self.clean_image_url(img_url)
                    if clean_url and clean_url not in images and 'icon' not in clean_url.lower():
                        images.append(clean_url)
            
            product['images'] = images[:10]  # Limit to 10 images
            product['main_image'] = images[0] if images else None
            
            # Description
            desc_elem = soup.find('div', id=re.compile(r'content-details|description'))
            if desc_elem:
                product['description'] = desc_elem.get_text(strip=True)[:500]
            
            # Add ingredients (already extracted)
            product['ingredients'] = ingredients
            
            # Stock status
            add_to_bag_btn = soup.find(text=re.compile(r'Add to Bag', re.IGNORECASE))
            product['in_stock'] = bool(add_to_bag_btn)
            
            # **CREATE PRODUCT FOLDER AND SAVE**
            folder_name = self.sanitize_folder_name(product.get('title', f"product_{product['product_id']}"))
            product_folder = os.path.join(output_dir, 'products', folder_name)
            images_folder = os.path.join(product_folder, 'images')
            os.makedirs(images_folder, exist_ok=True)
            
            # Download images to product folder
            downloaded_images = []
            if product.get('images'):
                print(f"    📷 Downloading {len(product['images'])} images...")
                for idx, img_url in enumerate(product['images']):
                    filepath = self.download_image(img_url, idx, images_folder)
                    if filepath:
                        # Store relative path
                        downloaded_images.append(os.path.basename(filepath))
            
            product['downloaded_images'] = downloaded_images
            
            # Save product info to JSON
            product_info_path = os.path.join(product_folder, 'product_info.json')
            with open(product_info_path, 'w', encoding='utf-8') as f:
                json.dump(product, f, ensure_ascii=False, indent=2)
            
            print(f"    ✅ Scraped: {product.get('title', 'Unknown')[:60]}...")
            print(f"       Folder: {folder_name}")
            print(f"       Ingredients: ✓ Found")
            
            return product
            
        except Exception as e:
            print(f"    ❌ Error scraping {url}: {str(e)}")
            return None
    
    def extract_ingredients(self, soup):
        """Extract ingredients from product page"""
        ingredients = {}
        
        # Look for ingredient content
        for elem in soup.find_all(['div', 'p', 'span']):
            text = elem.get_text()
            
            # Check if this element contains ingredients
            if 'ingredient' in text.lower() and len(text) > 50:
                # Extract ingredients text
                if 'Shampoo Ingredients:' in text:
                    # Split by product type
                    shampoo_match = re.search(r'Shampoo Ingredients:(.*?)(?:Hair Mask Ingredients:|$)', text, re.DOTALL)
                    if shampoo_match:
                        ingredients['shampoo'] = self.clean_ingredients(shampoo_match.group(1))
                    
                    mask_match = re.search(r'Hair Mask Ingredients:(.*?)(?:$|Read More)', text, re.DOTALL)
                    if mask_match:
                        ingredients['hair_mask'] = self.clean_ingredients(mask_match.group(1))
                else:
                    # Single product
                    ing_text = re.split(r'Ingredients?:', text, flags=re.IGNORECASE)
                    if len(ing_text) > 1:
                        ingredients['main'] = self.clean_ingredients(ing_text[1])
                
                if ingredients:
                    break
        
        return ingredients if ingredients else None
    
    def clean_ingredients(self, ingredients_text):
        """Clean and parse ingredients list"""
        if not ingredients_text:
            return None
        
        # Remove extra whitespace and common non-ingredient text
        ingredients_text = re.sub(r'Read More.*$', '', ingredients_text, flags=re.IGNORECASE)
        ingredients_text = re.sub(r'\s+', ' ', ingredients_text.strip())
        
        # Split by common separators
        separators = [' • ', ' / ', ', ']
        ingredient_list = [ingredients_text]
        
        for sep in separators:
            if sep in ingredients_text:
                ingredient_list = [i.strip() for i in ingredients_text.split(sep) if i.strip()]
                break
        
        # Clean each ingredient
        cleaned = [ing for ing in ingredient_list if ing and len(ing) > 2 and len(ing) < 200]
        
        return cleaned[:50] if cleaned else None  # Limit to 50 ingredients
    
    def clean_price(self, price_str):
        """Extract numeric price"""
        if not price_str:
            return None
        price_str = price_str.replace('₹', '').replace(',', '').replace('Rs', '').strip()
        match = re.search(r'(\d+)', price_str)
        return int(match.group(1)) if match else None
    
    def clean_image_url(self, url):
        """Clean and normalize image URL"""
        if not url:
            return None
        url = url.split('?')[0]
        if url.startswith('//'):
            url = 'https:' + url
        return url
    
    def extract_product_id(self, url):
        """Extract product ID from URL"""
        match = re.search(r'productId=(\d+)', url)
        if match:
            return match.group(1)
        match = re.search(r'/p/(\d+)', url)
        return match.group(1) if match else url.split('/')[-1]
    
    def download_image(self, image_url, index, images_folder):
        """Download product image to specific folder"""
        try:
            import requests
            response = requests.get(image_url, timeout=10)
            response.raise_for_status()
            
            ext = os.path.splitext(image_url.split('?')[0])[1] or '.jpg'
            filename = f"image_{index}{ext}"
            filepath = os.path.join(images_folder, filename)
            
            with open(filepath, 'wb') as f:
                f.write(response.content)
            
            return filepath
            
        except Exception as e:
            print(f"      ⚠️  Error downloading image: {str(e)}")
            return None
    
    def scrape_all(self, start_page=1, end_page=71, output_dir='data/raw/nykaa', delay=3):
        """Scrape all products from Nykaa shampoo pages"""
        print(f"🚀 Starting Nykaa Shampoo Scraper (Selenium)")
        print(f"   Pages: {start_page} to {end_page}")
        print(f"   Delay: {delay}s between requests")
        print(f"   ⚠️  Products without ingredients will be SKIPPED")
        print(f"   📁 Folder structure: products/[product-name]/images/ + product_info.json")
        
        # Initialize Selenium driver
        print("\n🌐 Initializing Chrome WebDriver...")
        self.init_driver()
        
        # Create output directories
        os.makedirs(f"{output_dir}/products", exist_ok=True)
        
        try:
            # Step 1: Collect all product URLs
            print(f"\n{'='*60}")
            print("STEP 1: Collecting Product URLs")
            print(f"{'='*60}")
            
            all_product_urls = []
            for page_num in range(start_page, end_page + 1):
                product_links = self.get_product_links_from_page(page_num)
                all_product_urls.extend(product_links)
                time.sleep(delay)
                
                if page_num % 10 == 0:
                    print(f"\n💾 Progress: {len(all_product_urls)} URLs collected so far...")
            
            # Remove duplicates
            all_product_urls = list(set(all_product_urls))
            print(f"\n✅ Total unique products found: {len(all_product_urls)}")
            
            # Save URLs
            urls_file = os.path.join(output_dir, 'product_urls.json')
            with open(urls_file, 'w') as f:
                json.dump(all_product_urls, f, indent=2)
            print(f"💾 URLs saved to: {urls_file}")
            
            # Step 2: Scrape each product
            print(f"\n{'='*60}")
            print("STEP 2: Scraping Product Details (Only with Ingredients)")
            print(f"{'='*60}")
            
            for i, url in enumerate(all_product_urls, 1):
                print(f"\n[{i}/{len(all_product_urls)}]")
                
                product = self.scrape_product(url, output_dir)
                if product:
                    self.products.append(product)
                    
                    # Save progress every 50 products
                    if len(self.products) % 50 == 0:
                        print(f"\n💾 Progress checkpoint: {len(self.products)} products scraped, {self.skipped_count} skipped")
                
                # Rate limiting
                time.sleep(delay)
            
            # Generate summary
            self.generate_summary(output_dir)
            
            print(f"\n\n{'='*60}")
            print("✅ SCRAPING COMPLETE!")
            print(f"{'='*60}")
            print(f"📊 Total products scraped: {len(self.products)}")
            print(f"⚠️  Products skipped (no ingredients): {self.skipped_count}")
            print(f"📁 Products saved in: {output_dir}/products/")
            print(f"📈 Summary saved to: {output_dir}/summary.json")
            
        finally:
            # Always close the browser
            if self.driver:
                print("\n🔒 Closing browser...")
                self.driver.quit()
    
    def generate_summary(self, output_dir):
        """Generate scraping summary statistics"""
        summary = {
            'total_products': len(self.products),
            'products_skipped': self.skipped_count,
            'scraped_at': datetime.now().isoformat(),
            'source': 'nykaa',
            'category': 'shampoo',
            'statistics': {
                'with_ingredients': len(self.products),  # All have ingredients now
                'with_images': sum(1 for p in self.products if p.get('images')),
                'with_rating': sum(1 for p in self.products if p.get('rating')),
                'with_description': sum(1 for p in self.products if p.get('description')),
                'in_stock': sum(1 for p in self.products if p.get('in_stock')),
            },
            'brands': sorted(list(set(p.get('brand') for p in self.products if p.get('brand')))),
            'price_range': {
                'min': min((p.get('current_price', 0) for p in self.products if p.get('current_price')), default=0),
                'max': max((p.get('current_price', 0) for p in self.products if p.get('current_price')), default=0),
            },
            'product_folders': [self.sanitize_folder_name(p.get('title', f"product_{p['product_id']}")) for p in self.products]
        }
        
        summary_file = os.path.join(output_dir, 'summary.json')
        with open(summary_file, 'w', encoding='utf-8') as f:
            json.dump(summary, f, ensure_ascii=False, indent=2)
        
        print(f"\n📊 Summary Statistics:")
        print(f"   Total products with ingredients: {summary['total_products']}")
        print(f"   Products skipped (no ingredients): {summary['products_skipped']}")
        print(f"   With images: {summary['statistics']['with_images']}")
        print(f"   In stock: {summary['statistics']['in_stock']}")
        print(f"   Price range: ₹{summary['price_range']['min']} - ₹{summary['price_range']['max']}")
        print(f"   Unique brands: {len(summary['brands'])}")
        
        return summary


def main():
    """Main execution function"""
    scraper = NykaaShampooScraper()
    
    # Configuration
    START_PAGE = 1
    END_PAGE = 71  # Total 71 pages (1412 products)
    OUTPUT_DIR = 'data/raw/nykaa'
    DELAY = 3  # seconds between requests
    
    # For testing, start with fewer pages first
    # START_PAGE = 1
    # END_PAGE = 2
    
    scraper.scrape_all(
        start_page=START_PAGE,
        end_page=END_PAGE,
        output_dir=OUTPUT_DIR,
        delay=DELAY
    )


if __name__ == '__main__':
    main()

