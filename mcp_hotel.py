import uuid
from datetime import date as _date

from fastmcp import FastMCP

mcp = FastMCP("Hotel Booking Service")

HOTELS = {
    "HT001": {"name": "Hotel Sol Mallorca", "location": "Palma de Mallorca", "stars": 4, "price_per_night": 120.00, "rooms_available": 15, "amenities": ["Pool", "Spa", "Restaurant", "WiFi"]},
    "HT002": {"name": "Hostal Playa", "location": "Palma de Mallorca", "stars": 2, "price_per_night": 55.00, "rooms_available": 8, "amenities": ["WiFi", "Breakfast"]},
    "HT003": {"name": "Grand Hotel Roma", "location": "Rome", "stars": 5, "price_per_night": 250.00, "rooms_available": 5, "amenities": ["Pool", "Spa", "Restaurant", "Minibar", "Concierge"]},
    "HT004": {"name": "Pensione Bella Vista", "location": "Rome", "stars": 3, "price_per_night": 85.00, "rooms_available": 12, "amenities": ["WiFi", "Breakfast", "Terrace"]},
    "HT005": {"name": "Manhattan Suites", "location": "New York", "stars": 4, "price_per_night": 320.00, "rooms_available": 3, "amenities": ["Fitness", "Restaurant", "Rooftop Bar"]},
    "HT006": {"name": "Barcelona Beach Hotel", "location": "Barcelona", "stars": 4, "price_per_night": 140.00, "rooms_available": 20, "amenities": ["Pool", "Beach", "Restaurant", "WiFi"]},
    "HT007": {"name": "Antalya Resort & Spa", "location": "Antalya", "stars": 5, "price_per_night": 180.00, "rooms_available": 30, "amenities": ["All-Inclusive", "Pool", "Spa", "Beach", "Entertainment"]},
}

BOOKINGS: dict[str, dict] = {}


def _nights(check_in: str, check_out: str) -> int:
    try:
        ci = _date.fromisoformat(check_in.strip()[:10])
        co = _date.fromisoformat(check_out.strip()[:10])
        n = (co - ci).days
        return n if n > 0 else 1
    except Exception:
        return 1


@mcp.tool()
def search_hotels(location: str, stars_min: int = 1, max_price: float = 9999) -> str:
    """Search hotels by location (partial match), minimum stars and maximum
    price per night in EUR."""
    loc = (location or "").strip().lower()
    matches = []
    for hid, h in HOTELS.items():
        if loc and loc not in h["location"].lower():
            continue
        if h["stars"] < stars_min:
            continue
        if h["price_per_night"] > max_price:
            continue
        matches.append((hid, h))

    if not matches:
        return (f"No hotels found for '{location}' (min. {stars_min} stars, "
                f"max. {max_price:.0f} EUR/night).")

    lines = [f"{len(matches)} hotel(s) found:"]
    for hid, h in matches:
        lines.append(
            f"- {hid}: {h['name']} | {h['location']} | {h['stars']} stars | "
            f"{h['price_per_night']:.2f} EUR/night | "
            f"{h['rooms_available']} rooms free | "
            f"amenities: {', '.join(h['amenities'])}"
        )
    return "\n".join(lines)


@mcp.tool()
def offer_hotel(hotel_id: str, guest_name: str = "", check_in: str = "",
                check_out: str = "", num_rooms: int = 1) -> str:
    """Create a NON-BINDING hotel offer (search/offer intent). Books
    nothing, changes no availability, issues no booking number."""
    hotel_id = (hotel_id or "").strip().upper()
    if hotel_id not in HOTELS:
        return (f"Error: hotel '{hotel_id}' does not exist. "
                f"Please search a valid hotel with search_hotels first.")
    h = HOTELS[hotel_id]
    if num_rooms < 1:
        num_rooms = 1
    nights = _nights(check_in, check_out)
    total = h["price_per_night"] * nights * num_rooms
    return (
        "NON-BINDING HOTEL OFFER (no booking)\n"
        f"Hotel: {h['name']} ({h['stars']} stars, {hotel_id})\n"
        f"Location: {h['location']}\n"
        f"Guest: {guest_name or '-'}\n"
        f"Check-in: {check_in or '-'} | Check-out: {check_out or '-'} "
        f"({nights} nights)\n"
        f"Rooms: {num_rooms}\n"
        f"Price per night: {h['price_per_night']:.2f} EUR\n"
        f"Estimated total price: {total:.2f} EUR\n"
        f"Note: this is a non-binding offer - NOTHING was booked."
    )


@mcp.tool()
def book_hotel(hotel_id: str, guest_name: str, check_in: str, check_out: str, num_rooms: int = 1) -> str:
    """BINDING hotel booking by hotel_id (e.g. 'HT001'), check_in/check_out
    as YYYY-MM-DD. Use only on explicit binding booking, else offer_hotel."""
    hotel_id = (hotel_id or "").strip().upper()
    if hotel_id not in HOTELS:
        return (f"Error: hotel '{hotel_id}' does not exist. "
                f"Please search a valid hotel with search_hotels first.")

    h = HOTELS[hotel_id]
    if num_rooms < 1:
        num_rooms = 1
    if h["rooms_available"] < num_rooms:
        return (f"Error: only {h['rooms_available']} rooms left in "
                f"{h['name']}.")

    nights = _nights(check_in, check_out)
    h["rooms_available"] -= num_rooms
    total = h["price_per_night"] * nights * num_rooms
    booking_id = "HB-" + uuid.uuid4().hex[:8].upper()
    BOOKINGS[booking_id] = {
        "hotel_id": hotel_id,
        "name": h["name"],
        "location": h["location"],
        "guest_name": guest_name,
        "check_in": check_in,
        "check_out": check_out,
        "nights": nights,
        "num_rooms": num_rooms,
        "price_per_night": h["price_per_night"],
        "total_price": total,
    }
    return (
        "HOTEL BOOKING CONFIRMED\n"
        f"Booking number: {booking_id}\n"
        f"Guest: {guest_name}\n"
        f"Hotel: {h['name']} ({h['stars']} stars, {hotel_id})\n"
        f"Location: {h['location']}\n"
        f"Check-in: {check_in} | Check-out: {check_out} ({nights} nights)\n"
        f"Rooms: {num_rooms}\n"
        f"Price per night: {h['price_per_night']:.2f} EUR\n"
        f"Total hotel price: {total:.2f} EUR"
    )


@mcp.tool()
def get_hotel_booking(booking_id: str) -> str:
    """Return the details of an existing hotel booking by booking number."""
    booking_id = (booking_id or "").strip().upper()
    b = BOOKINGS.get(booking_id)
    if not b:
        return f"No hotel booking found with number '{booking_id}'."
    return (
        f"Hotel booking {booking_id}:\n"
        f"Guest: {b['guest_name']}\n"
        f"Hotel: {b['name']} in {b['location']}\n"
        f"Check-in: {b['check_in']} | Check-out: {b['check_out']} "
        f"({b['nights']} nights)\n"
        f"Rooms: {b['num_rooms']}\n"
        f"Total price: {b['total_price']:.2f} EUR"
    )


if __name__ == "__main__":
    mcp.run()
