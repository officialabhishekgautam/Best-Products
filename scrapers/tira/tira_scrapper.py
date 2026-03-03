"""
Step 2: Scrape Product Details from Links CSV
Reads links from CSV and scrapes each product
"""

import os
import csv
import json
import time
import re
from urllib.parse import urljoin
from bs4 import BeautifulSoup
from selenium import webdriver
from selenium.webdriver.chrome.service import Service
from selenium.webdriver.chrome.options import Options
from selenium.webdriver.common.by import By
from selenium.webdriver.support.ui import WebDriverWait
from selenium.webdriver.support import expected_conditions as EC
from webdriver_manager.chrome import ChromeDriverManager
import requests


def setup_driver():
    """Setup Chrome driver"""
    chrome_options = Options()
    chrome_options.add_argument('--start-maximized')
    chrome_options.add_argument('--disable-blink-features=AutomationControlled')
    chrome_options.add_experimental_option("excludeSwitches", ["enable-automation"])
    
    driver = webdriver.Chrome(
        service=Service(ChromeDriverManager().install()),
        options=chrome_options
    )
    return driver


def sanitize_folder_name(name):
    """Convert product name to valid folder name"""
    # Remove invalid characters
    sanitized = re.sub(r'[<>:"/\\|?*]', '', name)
    sanitized = sanitized.strip()
    # Limit length
    return sanitized[:100]


def download_image(image_url, save_dir, filename):
    """Download image from URL"""
    try:
        filepath = os.path.join(save_dir, filename)
        if os.path.exists(filepath):
            return filepath
        
        headers = {
            'User-Agent': 'Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36',
            'Accept': 'image/webp,image/*,*/*;q=0.8',
            'Referer': 'https://www.tirabeauty.com',
        }
        
        response = requests.get(image_url, headers=headers, timeout=10, stream=True)
        response.raise_for_status()
        
        with open(filepath, 'wb') as f:
            for chunk in response.iter_content(chunk_size=8192):
                f.write(chunk)
        
        return filepath
    except Exception as e:
        return None


def extract_images(soup):
    """Extract all product images"""
    images = []
    
    # Method 1: Product gallery
    img_container = soup.find('div', class_=re.compile(r'productImageMain'))
    if img_container:
        img_tags = img_container.find_all('img', class_=re.compile(r'imageMain'))
        for img in img_tags:
            src = img.get('src', '')
            if src and 'tirabeauty.com' in src:
                # Get high-res version
                src = src.replace('resize-w:60', 'resize-w:1080')
                if src not in images:
                    images.append(src)
    
    # Method 2: Main display
    main_container = soup.find('div', class_=re.compile(r'productCurrentImageContainer'))
    if main_container:
        for img in main_container.find_all('img'):
            srcset = img.get('srcset', '')
            if srcset:
                # Extract 2x resolution
                urls = re.findall(r'(https://[^\s]+)\s+2x', srcset)
                if urls:
                    url = urls[0].strip()
                    if url not in images:
                        images.append(url)
    
    return images


def extract_ingredients_from_text(text):
    """Extract ingredients from description text"""
    if not text:
        return []
    
    # Look for "All Ingredients:" section
    pattern = r'All Ingredients?:(.*?)(?=How to Use:|About|$)'
    match = re.search(pattern, text, re.IGNORECASE | re.DOTALL)
    if match:
        ing_text = match.group(1).strip()
        ingredients = [ing.strip() for ing in ing_text.split(',') if ing.strip()]
        return ingredients
    return []


def scrape_product(driver, product_url):
    """Scrape single product details"""
    try:
        driver.get(product_url)
        time.sleep(4)
        
        # Wait for page load
        try:
            WebDriverWait(driver, 15).until(
                EC.presence_of_element_located((By.TAG_NAME, "h1"))
            )
        except:
            pass
        
        # Scroll to load all content
        driver.execute_script("window.scrollTo(0, document.body.scrollHeight);")
        time.sleep(2)
        driver.execute_script("window.scrollTo(0, 0);")
        time.sleep(1)
        
        soup = BeautifulSoup(driver.page_source, 'html.parser')
        
        # Extract Title
        title_elem = soup.find('h1', id='item_name')
        title = title_elem.get_text(strip=True) if title_elem else "N/A"
        
        if title == "N/A":
            return None
        
        # Extract Brand
        brand_link = soup.find('a', href=re.compile(r'/brand/'))
        brand = brand_link.get_text(strip=True) if brand_link else title.split()[0]
        
        # Extract Price
        price = "N/A"
        price_container = soup.find('div', class_=re.compile(r'productPrice'))
        if price_container:
            current_elem = price_container.find('span', id='item_price')
            if not current_elem:
                current_elem = price_container.find('span', class_=re.compile(r'currentAmount'))
            if current_elem:
                price = current_elem.get_text(strip=True)
        
        # Extract Rating
        rating = "N/A"
        num_ratings = "0"
        rating_section = soup.find('div', class_=re.compile(r'tira-feedback-service-average-rating-section'))
        if rating_section:
            rating_elem = rating_section.find('span', class_=re.compile(r'tira-feedback-service-average-rating'))
            if rating_elem:
                rating_text = rating_elem.get_text(strip=True)
                match = re.search(r'(\d+\.?\d*)', rating_text)
                if match:
                    rating = match.group(1)
            
            reviews_elem = rating_section.find('span', class_=re.compile(r'total-reviews'))
            if reviews_elem:
                reviews_text = reviews_elem.get_text(strip=True)
                match = re.search(r'(\d+)', reviews_text)
                if match:
                    num_ratings = match.group(1)
        
        # Extract Description
        description = ""
        desc_section = soup.find('div', attrs={'data-section': 'Product Description'})
        if desc_section:
            html_content = desc_section.find('div', class_=re.compile(r'htmlContent'))
            if html_content:
                description = html_content.get_text(separator='\n', strip=True)
        
        # Extract Ingredients
        all_ingredients = extract_ingredients_from_text(description)
        
        # Extract Super Ingredients
        super_ingredients = []
        super_section = soup.find('div', attrs={'data-section': 'Super ingredients'})
        if super_section:
            ing_items = super_section.find_all('div', class_=re.compile(r'categoryItem'))
            for item in ing_items:
                ing_name = item.find('span')
                if ing_name:
                    super_ingredients.append(ing_name.get_text(strip=True))
        
        # Extract Product Details
        product_details = {}
        details_section = soup.find('div', attrs={'data-section': 'Product Details'})
        if details_section:
            table_rows = details_section.find_all('div', class_=re.compile(r'pdpTable'))
            for row in table_rows:
                prop_elem = row.find('div', class_=re.compile(r'prop'))
                val_elem = row.find('div', class_=re.compile(r'val'))
                if prop_elem and val_elem:
                    prop = prop_elem.get_text(strip=True)
                    val = val_elem.get_text(strip=True)
                    product_details[prop] = val
        
        # Extract Images
        images = extract_images(soup)
        
        product_data = {
            'title': title,
            'brand': brand,
            'price': price,
            'rating': rating,
            'num_ratings': num_ratings,
            'description': description,
            'all_ingredients': all_ingredients,
            'super_ingredients': super_ingredients,
            'product_details': product_details,
            'image_urls': images,
            'product_url': product_url,
            'source': 'TiraBeauty'
        }
        
        return product_data
        
    except Exception as e:
        print(f"    ✗ Error: {e}")
        return None


def save_product_data(product_data, base_dir):
    """Save product data to folder structure"""
    if not product_data:
        return False
    
    # Create product folder
    folder_name = sanitize_folder_name(product_data['title'])
    product_dir = os.path.join(base_dir, folder_name)
    images_dir = os.path.join(product_dir, 'images')
    os.makedirs(images_dir, exist_ok=True)
    
    # Download images
    downloaded_images = []
    for idx, img_url in enumerate(product_data['image_urls'], 1):
        filename = f"image_{idx}.jpg"
        filepath = download_image(img_url, images_dir, filename)
        if filepath:
            downloaded_images.append(filename)
    
    product_data['downloaded_images'] = downloaded_images
    
    # Save product info as JSON
    json_file = os.path.join(product_dir, 'product_info.json')
    with open(json_file, 'w', encoding='utf-8') as f:
        json.dump(product_data, f, ensure_ascii=False, indent=2)
    
    return True


def read_links_from_csv(csv_file):
    """Read product URLs from CSV"""
    urls = []
    with open(csv_file, 'r', encoding='utf-8') as f:
        reader = csv.DictReader(f)
        for row in reader:
            url = row['Product URL'].strip()
            if url:
                urls.append(url)
    return urls


def main():
    """Main scraping function"""
    
    # Configuration
    CSV_FILE = "C:\\Users\\Douglas\\bestproducts\\tirabeauty_shampoo_links.csv"
    OUTPUT_DIR = "C:\\Users\\Douglas\\bestproducts\\data\\raw\\tirabeauty"
    
    print("="*60)
    print("  TIRABEAUTY PRODUCT SCRAPER - STEP 2")
    print("="*60)
    
    # Read links from CSV
    print(f"\nReading links from: {CSV_FILE}")
    try:
        product_urls = read_links_from_csv(CSV_FILE)
        print(f"✓ Loaded {len(product_urls)} product URLs")
    except FileNotFoundError:
        print(f"✗ CSV file not found: {CSV_FILE}")
        return
    except Exception as e:
        print(f"✗ Error reading CSV: {e}")
        return
    
    if not product_urls:
        print("✗ No URLs found in CSV!")
        return
    
    # Create output directory
    os.makedirs(OUTPUT_DIR, exist_ok=True)
    
    # Show sample URLs
    print("\nSample URLs:")
    for i, url in enumerate(product_urls[:3], 1):
        print(f"  {i}. {url}")
    print(f"  ... and {len(product_urls) - 3} more\n")
    
    # Estimate time
    est_time_mins = len(product_urls) * 5 / 60
    print(f"Estimated time: ~{est_time_mins:.1f} minutes ({est_time_mins/60:.1f} hours)")
    print(f"Output directory: {OUTPUT_DIR}\n")
    
    # Confirm
    try:
        input("Press ENTER to start scraping or Ctrl+C to cancel... ")
    except KeyboardInterrupt:
        print("\n\n✗ Cancelled")
        return
    
    # Initialize driver
    print("\nInitializing Chrome WebDriver...")
    driver = setup_driver()
    print("✓ WebDriver ready\n")
    
    print("="*60)
    print("SCRAPING PRODUCTS")
    print("="*60)
    
    success_count = 0
    failed_urls = []
    
    start_time = time.time()
    
    try:
        for idx, url in enumerate(product_urls, 1):
            print(f"\n[{idx}/{len(product_urls)}] Scraping...")
            print(f"  URL: {url}")
            
            product_data = scrape_product(driver, url)
            
            if product_data:
                # Display summary
                print(f"  ✓ {product_data['title'][:60]}...")
                print(f"    Brand: {product_data['brand']}")
                print(f"    Price: {product_data['price']} | Rating: {product_data['rating']}")
                print(f"    Ingredients: {len(product_data['all_ingredients'])}")
                print(f"    Images: {len(product_data['image_urls'])}")
                
                # Save
                if save_product_data(product_data, OUTPUT_DIR):
                    success_count += 1
                    if product_data['downloaded_images']:
                        print(f"    💾 Saved with {len(product_data['downloaded_images'])} images")
                else:
                    print(f"    ⚠️ Saved but with issues")
            else:
                failed_urls.append(url)
                print(f"  ✗ Failed to scrape")
            
            # Rate limiting
            time.sleep(3)
            
            # Progress update every 10 products
            if idx % 10 == 0:
                elapsed = time.time() - start_time
                rate = success_count / elapsed * 60 if elapsed > 0 else 0
                remaining = (len(product_urls) - idx) / rate if rate > 0 else 0
                
                print(f"\n  📊 Progress Report:")
                print(f"     Completed: {idx}/{len(product_urls)} ({idx/len(product_urls)*100:.1f}%)")
                print(f"     Successful: {success_count}/{idx} ({success_count/idx*100:.1f}%)")
                print(f"     Rate: ~{rate:.1f} products/min")
                print(f"     ETA: ~{remaining:.1f} minutes\n")
    
    except KeyboardInterrupt:
        print("\n\n⚠️ INTERRUPTED BY USER")
        print(f"Scraped {success_count} products before stopping")
    
    except Exception as e:
        print(f"\n\n✗ ERROR OCCURRED: {e}")
        import traceback
        traceback.print_exc()
    
    finally:
        # Save failed URLs
        if failed_urls:
            failed_file = os.path.join(OUTPUT_DIR, 'failed_urls.txt')
            with open(failed_file, 'w', encoding='utf-8') as f:
                for url in failed_urls:
                    f.write(url + '\n')
            print(f"\n⚠️ Saved {len(failed_urls)} failed URLs to: failed_urls.txt")
        
        # Calculate final stats
        elapsed_time = time.time() - start_time
        minutes = int(elapsed_time // 60)
        seconds = int(elapsed_time % 60)
        
        print("\n" + "="*60)
        print("SCRAPING COMPLETE!")
        print("="*60)
        print(f"Total attempted: {len(product_urls)}")
        print(f"Successfully scraped: {success_count}")
        print(f"Failed: {len(failed_urls)}")
        print(f"Success rate: {success_count/len(product_urls)*100:.1f}%")
        print(f"Time taken: {minutes} minutes {seconds} seconds")
        
        # Create summary file
        summary = {
            'scrape_date': time.strftime('%Y-%m-%d %H:%M:%S'),
            'total_attempted': len(product_urls),
            'successful': success_count,
            'failed': len(failed_urls),
            'success_rate': f"{success_count/len(product_urls)*100:.1f}%",
            'time_taken_minutes': minutes,
            'output_directory': OUTPUT_DIR,
            'source_csv': CSV_FILE
        }
        
        summary_file = os.path.join(OUTPUT_DIR, 'scraping_summary.json')
        with open(summary_file, 'w', encoding='utf-8') as f:
            json.dump(summary, f, indent=2, ensure_ascii=False)
        
        print(f"\n✓ Summary saved: scraping_summary.json")
        print(f"\n📁 All data saved in: {OUTPUT_DIR}")
        print(f"   Each product has its own folder with:")
        print(f"   - product_info.json (all details)")
        print(f"   - images/ folder (product images)")
        
        # Close browser
        print("\nClosing browser...")
        driver.quit()
        print("✓ Browser closed")
        
        print("\n" + "="*60)
        print("✅ SCRAPING SESSION COMPLETE!")
        print("="*60)


if __name__ == "__main__":
    main()

