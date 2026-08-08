import asyncio
import logging
from datetime import datetime, timezone

from app.core.database import connect_to_mongo, close_mongo_connection, get_collection

logging.basicConfig(level=logging.INFO)
logger = logging.getLogger("seed_rental_category_groups")

DEFAULT_GROUPS = [
    {
        "slug": "standard-5-seat-or-similar",
        "name": "Standard 5-Seat (Brio, Yaris or Similar)",
        "vendor_slug": "bro-dewata-fleet",
        "category_id": "transport",
        "service_types": ["rental"],
        "description": "Compact 5-seater self-drive vehicle, ideal for navigating city streets and tight roads in Bali.",
        "cover_url": "/static/uploads/units/tier-standart-b04bf6.webp",
        "is_published": True,
        "pricing": {
            "rental": {
                "daily_price": 47,
                "deposit_amount": 100,
                "min_days": 1,
                "currency": "USD"
            }
        },
        "transport": {
            "unit_type": "City Car",
            "tier": "standard",
            "brand": "Toyota / Honda",
            "model": "Standard 5-Seat",
            "specifications": {
                "passenger_capacity": 5,
                "luggage_capacity": 2
            },
            "example_models": ["Honda Brio", "Toyota Yaris", "Suzuki Swift"],
            "fleet_quantity": 5,
            "is_group_booking": True
        },
        "rental": {
            "unit_type": "city_car",
            "rental_type": "self_drive",
            "transmission": "automatic",
            "fuel": "petrol",
            "unit_status": "available",
            "documents_required": [
                "International Driving Permit (SIM International)",
                "Passport"
            ],
            "terms": [
                "Price excludes fuel",
                "Self Drive (Lepas Kunci) rental",
                "Refundable Security Deposit: $100"
            ]
        }
    },
    {
        "slug": "standard-6-seat-or-similar",
        "name": "Standard 6-Seat (Sienta, Freed or Similar)",
        "vendor_slug": "bro-dewata-fleet",
        "category_id": "transport",
        "service_types": ["rental"],
        "description": "Comfortable 6-seater vehicle with extra room for passengers and luggage.",
        "cover_url": "/static/uploads/units/tier-standart-b04bf6.webp",
        "is_published": True,
        "pricing": {
            "rental": {
                "daily_price": 57,
                "deposit_amount": 100,
                "min_days": 1,
                "currency": "USD"
            }
        },
        "transport": {
            "unit_type": "Minivan",
            "tier": "standard",
            "brand": "Toyota / Honda",
            "model": "Standard 6-Seat",
            "specifications": {
                "passenger_capacity": 6,
                "luggage_capacity": 3
            },
            "example_models": ["Toyota Sienta", "Honda Freed", "Daihatsu Luxio"],
            "fleet_quantity": 5,
            "is_group_booking": True
        },
        "rental": {
            "unit_type": "mpv",
            "rental_type": "self_drive",
            "transmission": "automatic",
            "fuel": "petrol",
            "unit_status": "available",
            "documents_required": [
                "International Driving Permit (SIM International)",
                "Passport"
            ],
            "terms": [
                "Price excludes fuel",
                "Self Drive (Lepas Kunci) rental",
                "Refundable Security Deposit: $100"
            ]
        }
    },
    {
        "slug": "standard-7-seat-avanza-or-similar",
        "name": "Standard 7-Seat (Avanza, Xenia or Similar)",
        "vendor_slug": "bro-dewata-fleet",
        "category_id": "transport",
        "service_types": ["rental"],
        "description": "Popular 7-seater MPV for families and groups exploring Bali with full flexibility.",
        "cover_url": "/static/uploads/units/tier-standart-b04bf6.webp",
        "is_published": True,
        "pricing": {
            "rental": {
                "daily_price": 69,
                "deposit_amount": 100,
                "min_days": 1,
                "currency": "USD"
            }
        },
        "transport": {
            "unit_type": "MPV",
            "tier": "standard",
            "brand": "Toyota / Daihatsu",
            "model": "Standard 7-Seat",
            "specifications": {
                "passenger_capacity": 7,
                "luggage_capacity": 3
            },
            "example_models": ["Toyota Avanza", "Daihatsu Xenia", "Suzuki Ertiga"],
            "fleet_quantity": 5,
            "is_group_booking": True
        },
        "rental": {
            "unit_type": "mpv",
            "rental_type": "self_drive",
            "transmission": "automatic",
            "fuel": "petrol",
            "unit_status": "available",
            "documents_required": [
                "International Driving Permit (SIM International)",
                "Passport"
            ],
            "terms": [
                "Price excludes fuel",
                "Self Drive (Lepas Kunci) rental",
                "Refundable Security Deposit: $100"
            ]
        }
    },
    {
        "slug": "premium-suv-fortuner-or-similar",
        "name": "Premium SUV (Fortuner, Pajero or Similar)",
        "vendor_slug": "bro-dewata-fleet",
        "category_id": "transport",
        "service_types": ["rental"],
        "description": "High-ground clearance, high-performance SUV for luxury and comfortable driving across Bali.",
        "cover_url": "/static/uploads/units/tier-premium-4ad902.webp",
        "is_published": True,
        "pricing": {
            "rental": {
                "daily_price": 110,
                "deposit_amount": 100,
                "min_days": 1,
                "currency": "USD"
            }
        },
        "transport": {
            "unit_type": "Premium SUV",
            "tier": "premium",
            "brand": "Toyota / Mitsubishi",
            "model": "Premium SUV",
            "specifications": {
                "passenger_capacity": 7,
                "luggage_capacity": 4
            },
            "example_models": ["Toyota Fortuner", "Mitsubishi Pajero Sport"],
            "fleet_quantity": 3,
            "is_group_booking": True
        },
        "rental": {
            "unit_type": "suv",
            "rental_type": "self_drive",
            "transmission": "automatic",
            "fuel": "diesel",
            "unit_status": "available",
            "documents_required": [
                "International Driving Permit (SIM International)",
                "Passport"
            ],
            "terms": [
                "Price excludes fuel",
                "Self Drive (Lepas Kunci) rental",
                "Refundable Security Deposit: $100"
            ]
        }
    }
]


async def seed_rental_groups():
    try:
        await connect_to_mongo()
    except Exception as exc:
        logger.warning("Could not connect to MongoDB (%s). Seeding skipped, but models and routes are fully updated.", exc)
        return

    products_col = get_collection("products")
    now = datetime.now(timezone.utc)

    # 1. Update existing rental products to ensure they have group attributes
    existing = await products_col.find({"category_id": "transport", "service_types": "rental"}).to_list(length=100)
    logger.info("Found %d existing rental products.", len(existing))

    for doc in existing:
        transport = doc.get("transport") or {}
        model_name = doc.get("name") or transport.get("model") or "Rental Unit"
        if not model_name.lower().endswith("or similar"):
            model_name = f"{model_name} or Similar"

        await products_col.update_one(
            {"_id": doc["_id"]},
            {
                "$set": {
                    "name": model_name,
                    "transport.example_models": transport.get("example_models") or [transport.get("model") or "Standard Unit"],
                    "transport.fleet_quantity": transport.get("fleet_quantity") or 1,
                    "transport.is_group_booking": True,
                    "rental.rental_type": "self_drive",
                    "rental.documents_required": [
                        "International Driving Permit (SIM International)",
                        "Passport"
                    ],
                    "rental.terms": [
                        "Price excludes fuel",
                        "Self Drive (Lepas Kunci) rental",
                        "Refundable Security Deposit: $100"
                    ],
                    "updated_at": now
                }
            }
        )

    # 2. Seed default categories if not present
    for group in DEFAULT_GROUPS:
        slug = group["slug"]
        found = await products_col.find_one({"slug": slug})
        if not found:
            group["created_at"] = now
            group["updated_at"] = now
            await products_col.insert_one(group)
            logger.info("Inserted new rental category group: %s", slug)
        else:
            await products_col.update_one(
                {"slug": slug},
                {
                    "$set": {
                        "name": group["name"],
                        "pricing": group["pricing"],
                        "transport": group["transport"],
                        "rental": group["rental"],
                        "updated_at": now
                    }
                }
            )
            logger.info("Updated rental category group: %s", slug)

    await close_mongo_connection()
    logger.info("Rental category seeding completed successfully!")


if __name__ == "__main__":
    asyncio.run(seed_rental_groups())
