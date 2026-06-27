# Tools package
from app.tools.doctor_search import find_top_doctors
from app.tools.clinic_nearby import find_nearby_clinics
from app.tools.clinic_doctors import find_doctors_by_clinic
from app.tools.nearby_doctors import find_nearby_doctors_by_specialty
from app.tools.affordable_doctors import find_affordable_doctors
from app.tools.appointment_check import check_doctor_schedule
from app.tools.specialty_search import list_specialties
from app.tools.geocoding import geocode_address
from app.tools.doctor_info import search_doctor_by_name, get_system_stats

ALL_TOOLS = [
    find_top_doctors,
    find_doctors_by_clinic,
    find_nearby_doctors_by_specialty,
    find_affordable_doctors,
    search_doctor_by_name,
    check_doctor_schedule,
    list_specialties,
    find_nearby_clinics,
    geocode_address,
    get_system_stats,
]
