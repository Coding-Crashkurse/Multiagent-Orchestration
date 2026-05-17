import uuid
from datetime import date as _date

from fastmcp import FastMCP

mcp = FastMCP("Car Rental Service")

CARS = {
    "CR001": {"company": "Europcar", "location": "Palma de Mallorca", "category": "Compact", "model": "VW Polo", "price_per_day": 35.00, "available": 8},
    "CR002": {"company": "Sixt", "location": "Palma de Mallorca", "category": "SUV", "model": "BMW X1", "price_per_day": 75.00, "available": 3},
    "CR003": {"company": "Hertz", "location": "Rome", "category": "Compact", "model": "Fiat 500", "price_per_day": 30.00, "available": 12},
    "CR004": {"company": "Europcar", "location": "Rome", "category": "Midsize", "model": "Alfa Romeo Giulia", "price_per_day": 65.00, "available": 4},
    "CR005": {"company": "Enterprise", "location": "New York", "category": "Midsize", "model": "Toyota Camry", "price_per_day": 55.00, "available": 10},
    "CR006": {"company": "Sixt", "location": "Barcelona", "category": "Convertible", "model": "BMW 2 Series Convertible", "price_per_day": 90.00, "available": 2},
    "CR007": {"company": "Europcar", "location": "Antalya", "category": "Compact", "model": "Renault Clio", "price_per_day": 25.00, "available": 15},
}

BOOKINGS: dict[str, dict] = {}


def _days(pickup_date: str, return_date: str) -> int:
    try:
        pd = _date.fromisoformat(pickup_date.strip()[:10])
        rd = _date.fromisoformat(return_date.strip()[:10])
        n = (rd - pd).days
        return n if n > 0 else 1
    except Exception:
        return 1


@mcp.tool()
def search_cars(location: str, category: str = "", max_price: float = 9999) -> str:
    """Search rental cars by location (partial match), optional category
    and maximum price per day in EUR."""
    loc = (location or "").strip().lower()
    cat = (category or "").strip().lower()
    matches = []
    for cid, c in CARS.items():
        if loc and loc not in c["location"].lower():
            continue
        if cat and cat not in c["category"].lower():
            continue
        if c["price_per_day"] > max_price:
            continue
        matches.append((cid, c))

    if not matches:
        return (f"No rental cars found for '{location}'"
                f"{f' (category {category})' if category else ''}.")

    lines = [f"{len(matches)} rental car(s) found:"]
    for cid, c in matches:
        lines.append(
            f"- {cid}: {c['company']} | {c['model']} ({c['category']}) | "
            f"{c['location']} | {c['price_per_day']:.2f} EUR/day | "
            f"{c['available']} available"
        )
    return "\n".join(lines)


@mcp.tool()
def offer_car(car_id: str, renter_name: str = "", pickup_date: str = "",
              return_date: str = "") -> str:
    """Create a NON-BINDING car rental offer (search/offer intent). Books
    nothing, changes no availability, issues no booking number."""
    car_id = (car_id or "").strip().upper()
    if car_id not in CARS:
        return (f"Error: rental car '{car_id}' does not exist. "
                f"Please search a valid vehicle with search_cars first.")
    c = CARS[car_id]
    days = _days(pickup_date, return_date)
    total = c["price_per_day"] * days
    return (
        "NON-BINDING CAR RENTAL OFFER (no booking)\n"
        f"Vehicle: {c['company']} {c['model']} ({c['category']}, {car_id})\n"
        f"Location: {c['location']}\n"
        f"Renter: {renter_name or '-'}\n"
        f"Pickup: {pickup_date or '-'} | Return: {return_date or '-'} "
        f"({days} days)\n"
        f"Price per day: {c['price_per_day']:.2f} EUR\n"
        f"Estimated total price: {total:.2f} EUR\n"
        f"Note: this is a non-binding offer - NOTHING was booked."
    )


@mcp.tool()
def book_car(car_id: str, renter_name: str, pickup_date: str, return_date: str) -> str:
    """BINDING car rental booking by car_id (e.g. 'CR001'),
    pickup/return as YYYY-MM-DD. Use only on explicit binding booking."""
    car_id = (car_id or "").strip().upper()
    if car_id not in CARS:
        return (f"Error: rental car '{car_id}' does not exist. "
                f"Please search a valid vehicle with search_cars first.")

    c = CARS[car_id]
    if c["available"] < 1:
        return (f"Error: {c['model']} in {c['location']} is no longer "
                f"available.")

    days = _days(pickup_date, return_date)
    c["available"] -= 1
    total = c["price_per_day"] * days
    booking_id = "CB-" + uuid.uuid4().hex[:8].upper()
    BOOKINGS[booking_id] = {
        "car_id": car_id,
        "company": c["company"],
        "model": c["model"],
        "category": c["category"],
        "location": c["location"],
        "renter_name": renter_name,
        "pickup_date": pickup_date,
        "return_date": return_date,
        "days": days,
        "price_per_day": c["price_per_day"],
        "total_price": total,
    }
    return (
        "CAR RENTAL BOOKING CONFIRMED\n"
        f"Booking number: {booking_id}\n"
        f"Renter: {renter_name}\n"
        f"Vehicle: {c['company']} {c['model']} ({c['category']}, {car_id})\n"
        f"Location: {c['location']}\n"
        f"Pickup: {pickup_date} | Return: {return_date} ({days} days)\n"
        f"Price per day: {c['price_per_day']:.2f} EUR\n"
        f"Total car rental price: {total:.2f} EUR"
    )


@mcp.tool()
def get_car_booking(booking_id: str) -> str:
    """Return the details of an existing car rental booking by number."""
    booking_id = (booking_id or "").strip().upper()
    b = BOOKINGS.get(booking_id)
    if not b:
        return f"No car rental booking found with number '{booking_id}'."
    return (
        f"Car rental booking {booking_id}:\n"
        f"Renter: {b['renter_name']}\n"
        f"Vehicle: {b['company']} {b['model']} ({b['category']})\n"
        f"Location: {b['location']}\n"
        f"Pickup: {b['pickup_date']} | Return: {b['return_date']} "
        f"({b['days']} days)\n"
        f"Total price: {b['total_price']:.2f} EUR"
    )


if __name__ == "__main__":
    mcp.run()
