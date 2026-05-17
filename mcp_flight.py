import uuid

from fastmcp import FastMCP

mcp = FastMCP("Flight Booking Service")

FLIGHTS = {
    "FL001": {"airline": "Lufthansa", "from": "Munich (MUC)", "to": "Palma de Mallorca (PMI)", "departure": "2025-08-15 08:30", "arrival": "2025-08-15 10:45", "price": 189.00, "seats_available": 42},
    "FL002": {"airline": "Eurowings", "from": "Munich (MUC)", "to": "Palma de Mallorca (PMI)", "departure": "2025-08-15 14:00", "arrival": "2025-08-15 16:15", "price": 129.00, "seats_available": 15},
    "FL003": {"airline": "Lufthansa", "from": "Munich (MUC)", "to": "Rome Fiumicino (FCO)", "departure": "2025-08-15 09:00", "arrival": "2025-08-15 10:30", "price": 159.00, "seats_available": 38},
    "FL004": {"airline": "Ryanair", "from": "Munich (MUC)", "to": "Barcelona (BCN)", "departure": "2025-08-15 06:30", "arrival": "2025-08-15 08:45", "price": 79.00, "seats_available": 3},
    "FL005": {"airline": "Lufthansa", "from": "Munich (MUC)", "to": "New York JFK (JFK)", "departure": "2025-08-15 11:00", "arrival": "2025-08-15 14:30", "price": 549.00, "seats_available": 22},
    "FL006": {"airline": "Condor", "from": "Munich (MUC)", "to": "Antalya (AYT)", "departure": "2025-08-15 07:00", "arrival": "2025-08-15 11:30", "price": 199.00, "seats_available": 50},
    "FL007": {"airline": "Eurowings", "from": "Palma de Mallorca (PMI)", "to": "Munich (MUC)", "departure": "2025-08-22 17:00", "arrival": "2025-08-22 19:15", "price": 139.00, "seats_available": 28},
    "FL008": {"airline": "Lufthansa", "from": "Rome Fiumicino (FCO)", "to": "Munich (MUC)", "departure": "2025-08-22 18:00", "arrival": "2025-08-22 19:30", "price": 169.00, "seats_available": 33},
}

BOOKINGS: dict[str, dict] = {}


@mcp.tool()
def search_flights(origin: str, destination: str, date: str = "") -> str:
    """Search available flights by origin, destination and optional date
    (YYYY-MM-DD). Partial city-name matches are allowed."""
    o = (origin or "").strip().lower()
    d = (destination or "").strip().lower()
    dt = (date or "").strip()

    matches = []
    for fid, f in FLIGHTS.items():
        if o and o not in f["from"].lower():
            continue
        if d and d not in f["to"].lower():
            continue
        if dt and not f["departure"].startswith(dt):
            continue
        matches.append((fid, f))

    if not matches:
        return (f"No flights found for '{origin}' -> '{destination}'"
                f"{f' on {date}' if date else ''}.")

    lines = [f"{len(matches)} flight(s) found:"]
    for fid, f in matches:
        lines.append(
            f"- {fid}: {f['airline']} | {f['from']} -> {f['to']} | "
            f"departure {f['departure']}, arrival {f['arrival']} | "
            f"{f['price']:.2f} EUR per person | {f['seats_available']} seats free"
        )
    return "\n".join(lines)


@mcp.tool()
def offer_flight(flight_id: str, passenger_name: str = "",
                 num_passengers: int = 1) -> str:
    """Create a NON-BINDING flight offer (search/offer intent). Books
    nothing, changes no availability, issues no booking number."""
    flight_id = (flight_id or "").strip().upper()
    if flight_id not in FLIGHTS:
        return (f"Error: flight '{flight_id}' does not exist. "
                f"Please search a valid flight with search_flights first.")
    f = FLIGHTS[flight_id]
    if num_passengers < 1:
        num_passengers = 1
    total = f["price"] * num_passengers
    return (
        "NON-BINDING FLIGHT OFFER (no booking)\n"
        f"Flight: {f['airline']} ({flight_id})\n"
        f"Route: {f['from']} -> {f['to']}\n"
        f"Departure: {f['departure']} | Arrival: {f['arrival']}\n"
        f"Travellers: {passenger_name or '-'} ({num_passengers} person(s))\n"
        f"Price per person: {f['price']:.2f} EUR\n"
        f"Estimated total price: {total:.2f} EUR\n"
        f"Note: this is a non-binding offer - NOTHING was booked."
    )


@mcp.tool()
def book_flight(flight_id: str, passenger_name: str, num_passengers: int = 1) -> str:
    """BINDING flight booking by flight_id (e.g. 'FL002'). Use only on
    explicit binding booking, otherwise use offer_flight."""
    flight_id = (flight_id or "").strip().upper()
    if flight_id not in FLIGHTS:
        return (f"Error: flight '{flight_id}' does not exist. "
                f"Please search a valid flight with search_flights first.")

    f = FLIGHTS[flight_id]
    if num_passengers < 1:
        num_passengers = 1
    if f["seats_available"] < num_passengers:
        return (f"Error: only {f['seats_available']} seats left for "
                f"{flight_id}, requested: {num_passengers}.")

    f["seats_available"] -= num_passengers
    total = f["price"] * num_passengers
    booking_id = "FB-" + uuid.uuid4().hex[:8].upper()
    BOOKINGS[booking_id] = {
        "flight_id": flight_id,
        "passenger_name": passenger_name,
        "num_passengers": num_passengers,
        "airline": f["airline"],
        "from": f["from"],
        "to": f["to"],
        "departure": f["departure"],
        "arrival": f["arrival"],
        "price_per_person": f["price"],
        "total_price": total,
    }
    return (
        "FLIGHT BOOKING CONFIRMED\n"
        f"Booking number: {booking_id}\n"
        f"Passenger: {passenger_name} ({num_passengers} person(s))\n"
        f"Airline: {f['airline']} ({flight_id})\n"
        f"Route: {f['from']} -> {f['to']}\n"
        f"Departure: {f['departure']} | Arrival: {f['arrival']}\n"
        f"Price per person: {f['price']:.2f} EUR\n"
        f"Total flight price: {total:.2f} EUR"
    )


@mcp.tool()
def get_booking(booking_id: str) -> str:
    """Return the details of an existing flight booking by booking number."""
    booking_id = (booking_id or "").strip().upper()
    b = BOOKINGS.get(booking_id)
    if not b:
        return f"No flight booking found with number '{booking_id}'."
    return (
        f"Flight booking {booking_id}:\n"
        f"Passenger: {b['passenger_name']} ({b['num_passengers']} person(s))\n"
        f"Airline: {b['airline']} ({b['flight_id']})\n"
        f"Route: {b['from']} -> {b['to']}\n"
        f"Departure: {b['departure']} | Arrival: {b['arrival']}\n"
        f"Total price: {b['total_price']:.2f} EUR"
    )


if __name__ == "__main__":
    mcp.run()
