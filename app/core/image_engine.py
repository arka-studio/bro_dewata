import os
import uuid
from PIL import Image
from fastapi import UploadFile

from app.core.config import settings

# Define upload directory
UPLOAD_DIR = settings.UPLOAD_DIR
os.makedirs(UPLOAD_DIR, exist_ok=True)

def slugify_filename(parts: list[str]) -> str:
    """Create a slug for filename: [Type]-[Brand]-[Model]-[Plate]"""
    # Filter empty parts and slugify each
    slug = "-".join([str(p).lower().replace(" ", "-") for p in parts if p])
    return "".join(c for c in slug if c.isalnum() or c == "-")

async def process_logo_to_webp(file: UploadFile) -> str:
    """
    Process an uploaded image:
    1. Read the file
    2. Convert to WebP using Pillow
    3. Save to static directory
    4. Return the relative URL
    """
    # Generate a unique filename
    ext = ".webp"
    unique_name = f"{uuid.uuid4()}{ext}"
    save_path = os.path.join(UPLOAD_DIR, unique_name)
    
    # Open image with Pillow
    try:
        img = Image.open(file.file)
        
        # Ensure it's in a compatible mode for WebP
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGBA")
        else:
            img = img.convert("RGB")
            
        # Optional: Resize to a standard logo size (e.g., max 512x512)
        img.thumbnail((512, 512), Image.Resampling.LANCZOS)
        
        # Save as WebP
        img.save(save_path, "WEBP", quality=settings.WEBP_QUALITY)
        
        # Return the URL path
        return f"static/uploads/logos/{unique_name}"
    except Exception as e:
        print(f"Error processing logo: {e}")
        raise e

async def process_product_image(file: UploadFile, type_str: str, brand: str, model: str, plate: str) -> str:
    """
    Process product image with slugified naming: [Type]-[Brand]-[Model]-[Plate].webp
    """
    base_name = slugify_filename([type_str, brand, model, plate])
    unique_suffix = uuid.uuid4().hex[:6]
    filename = f"{base_name}-{unique_suffix}.webp"
    
    save_dir = os.path.join(UPLOAD_DIR, "products")
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, filename)
    
    try:
        img = Image.open(file.file)
        if img.mode in ("RGBA", "P"):
            img = img.convert("RGBA")
        else:
            img = img.convert("RGB")
            
        # Standardize product image size
        img.thumbnail((settings.MAX_IMAGE_DIMENSION, settings.MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)
        
        img.save(save_path, "WEBP", quality=settings.WEBP_QUALITY)
        return f"static/uploads/products/{filename}"
    except Exception as e:
        print(f"Error processing product image: {e}")
        raise e
async def process_category_image(file: UploadFile, category_id: str) -> str:
    """Process category cover image."""
    filename = f"cat-{category_id}-{uuid.uuid4().hex[:6]}.webp"
    save_dir = os.path.join(UPLOAD_DIR, "categories")
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, filename)
    
    try:
        img = Image.open(file.file)
        img.thumbnail((settings.MAX_IMAGE_DIMENSION, settings.MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)
        img.save(save_path, "WEBP", quality=settings.WEBP_QUALITY)
        return f"static/uploads/categories/{filename}"
    except Exception as e:
        print(f"Error processing category image: {e}")
        raise e
async def process_tier_image(file: UploadFile, tier_id: str) -> str:
    """Process transport tier cover image."""
    filename = f"tier-{tier_id}-{uuid.uuid4().hex[:6]}.webp"
    save_dir = os.path.join(UPLOAD_DIR, "units")
    os.makedirs(save_dir, exist_ok=True)
    save_path = os.path.join(save_dir, filename)
    
    try:
        img = Image.open(file.file)
        img.thumbnail((settings.MAX_IMAGE_DIMENSION, settings.MAX_IMAGE_DIMENSION), Image.Resampling.LANCZOS)
        img.save(save_path, "WEBP", quality=settings.WEBP_QUALITY)
        return f"static/uploads/units/{filename}"
    except Exception as e:
        print(f"Error processing tier image: {e}")
        raise e
