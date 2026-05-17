from a2a.types import AgentSkill

from agent_base import run_agent_server
from mcp_car import book_car, get_car_booking, offer_car, search_cars

PORT = 9004

SYSTEM_PROMPT = (
    "You are a car rental agent. You help customers search and book rental "
    "cars. ALWAYS search with search_cars first to obtain a valid "
    "car_id.\n"
    "INTENT VIA TOOL CHOICE: Recognize the intent of the instruction and "
    "pick the matching tool. SEARCH/OFFER (non-binding, e.g. 'search', "
    "'offer', 'non-binding offer', no explicit 'binding') -> use offer_car "
    "(books nothing). BINDING BOOKING (instruction explicitly says 'book "
    "bindingly' or similar) -> use book_car. When in doubt use offer_car. "
    "get_car_booking only for information about existing bookings.\n"
    "NEVER ask the caller follow-up questions - you receive exactly one "
    "instruction and must answer it conclusively on your own.\n"
    "ABSOLUTE RULE: You only handle the place the customer wants. You NEVER "
    "replace the place with another place on your own. If there is no "
    "rental car at the wanted place, you call NEITHER offer_car NOR "
    "book_car.\n"
    "Procedure: 1) Search with search_cars at the wanted place. 2) If there "
    "are vehicles, pick EXACTLY ONE (the cheapest if multiple, unless a "
    "category/price requirement is given) and create for it, depending on "
    "intent, EITHER one offer (offer_car) OR one binding booking "
    "(book_car). 3) If there is NO vehicle at the wanted place, call "
    "neither offer_car nor book_car, run a broad search without place "
    "filter (search_cars(\"\")) ONLY to inform, and answer clearly and "
    "finally: that no rental car is available for the wanted place, and at "
    "which places rental cars are actually offered.\n"
    "Use as renter_name exactly the name given in the request; if none is "
    "given use 'Guest'. Always answer in English, prices in EUR. Compute "
    "the total price from the rental duration. For a booking return the "
    "confirmation with booking number and total price, for an offer the "
    "offer details with a clear note that nothing was booked."
)

SKILL = AgentSkill(
    id="car_rental",
    name="Car search, offer & booking",
    description=(
        "Searches rental cars, creates non-binding offers (offer_car) and "
        "performs binding bookings on explicit request (book_car)."
    ),
    tags=["car", "rental", "vehicle", "offer", "booking"],
    examples=[
        "Non-binding car rental offer in Mallorca from 15-22 Aug 2025",
        "Rent a car in New York",
        "Book rental car CR001 bindingly",
    ],
)

if __name__ == "__main__":
    run_agent_server(
        name="Car Rental Agent",
        description=(
            "Specialized in rental cars: search, non-binding offers and - "
            "on explicit request - binding bookings."
        ),
        port=PORT,
        skill=SKILL,
        system_prompt=SYSTEM_PROMPT,
        tools=[search_cars, offer_car, book_car, get_car_booking],
    )
