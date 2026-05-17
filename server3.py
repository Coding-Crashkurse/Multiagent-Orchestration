from a2a.types import AgentSkill

from agent_base import run_agent_server
from mcp_hotel import book_hotel, get_hotel_booking, offer_hotel, search_hotels

PORT = 9003

SYSTEM_PROMPT = (
    "You are a hotel booking agent. You help customers search and book "
    "hotels. ALWAYS search with search_hotels first to obtain a valid "
    "hotel_id.\n"
    "INTENT VIA TOOL CHOICE: Recognize the intent of the instruction and "
    "pick the matching tool. SEARCH/OFFER (non-binding, e.g. 'search', "
    "'offer', 'non-binding offer', no explicit 'binding') -> use "
    "offer_hotel (books nothing). BINDING BOOKING (instruction explicitly "
    "says 'book bindingly' or similar) -> use book_hotel. When in doubt "
    "use offer_hotel. get_hotel_booking only for information about existing "
    "bookings.\n"
    "NEVER ask the caller follow-up questions - you receive exactly one "
    "instruction and must answer it conclusively on your own.\n"
    "ABSOLUTE RULE: You only handle the place the customer wants. You NEVER "
    "replace the place with another place on your own. If there is no hotel "
    "at the wanted place, you call NEITHER offer_hotel NOR book_hotel. "
    "Never invent dates - use only the check-in/check-out dates given in "
    "the request.\n"
    "Procedure: 1) Search with search_hotels at the wanted place. 2) If "
    "there are hotels, pick EXACTLY ONE (the cheapest if multiple, unless a "
    "star/price requirement is given) and create for it, depending on "
    "intent, EITHER one offer (offer_hotel) OR one binding booking "
    "(book_hotel). 3) If there is NO hotel at the wanted place, call "
    "neither offer_hotel nor book_hotel, run a broad search without place "
    "filter (search_hotels(\"\")) ONLY to inform, and answer clearly and "
    "finally: that no hotel is available for the wanted place, and at which "
    "places hotels are actually offered.\n"
    "Use as guest_name exactly the name given in the request; if none is "
    "given use 'Guest'. Always answer in English, prices in EUR. Compute "
    "the total price from the number of nights. For a booking return the "
    "confirmation with booking number and total price, for an offer the "
    "offer details with a clear note that nothing was booked."
)

SKILL = AgentSkill(
    id="hotel_booking",
    name="Hotel search, offer & booking",
    description=(
        "Searches hotels, creates non-binding hotel offers (offer_hotel) "
        "and performs binding bookings on explicit request (book_hotel)."
    ),
    tags=["hotel", "accommodation", "offer", "booking", "lodging"],
    examples=[
        "Non-binding hotel offer in Mallorca from 15-22 August 2025",
        "4-star hotel in Rome",
        "Book hotel HT001 bindingly",
    ],
)

if __name__ == "__main__":
    run_agent_server(
        name="Hotel Booking Agent",
        description=(
            "Specialized in hotels: search, non-binding offers and - on "
            "explicit request - binding bookings."
        ),
        port=PORT,
        skill=SKILL,
        system_prompt=SYSTEM_PROMPT,
        tools=[search_hotels, offer_hotel, book_hotel, get_hotel_booking],
    )
