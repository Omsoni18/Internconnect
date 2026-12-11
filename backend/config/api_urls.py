from django.urls import include, path
from rest_framework.routers import DefaultRouter

from accounts import api as accounts
from adminpanel import api as admin_api
from applications import api as applications
from companies import api as companies
from companies import along_route, contributions
from companies import reviews as company_reviews
from core import areas, geo, places, village_tiles
from internships import api as internships
from interviews import api as interviews
from notifications import api as notifications
from students import api as students
from students import saved_places

router = DefaultRouter(trailing_slash=True)
router.include_root_view = False
router.register("internships", internships.InternshipViewSet, basename="internship")
router.register("company/internships", internships.ManageInternshipViewSet, basename="manage-internship")
router.register("student/educations", students.EducationViewSet, basename="education")
router.register("student/experiences", students.ExperienceViewSet, basename="experience")
router.register("student/projects", students.ProjectViewSet, basename="project")
router.register("student/certifications", students.CertificationViewSet, basename="certification")
router.register("student/resumes", students.ResumeViewSet, basename="resume")
router.register("applications", applications.StudentApplicationViewSet, basename="application")
router.register("company/applications", applications.CompanyApplicationViewSet, basename="company-application")
router.register("interviews", interviews.StudentInterviewViewSet, basename="interview")
router.register("company/interviews", interviews.CompanyInterviewViewSet, basename="company-interview")
router.register("notifications", notifications.NotificationViewSet, basename="notification")
router.register("admin/categories", admin_api.CategoryAdminViewSet, basename="admin-category")

auth_patterns = [
    path("config/", accounts.auth_config),
    path("register/", accounts.register),
    path("verify-email/", accounts.verify_email),
    path("resend-verification/", accounts.resend_verification),
    path("login/", accounts.login),
    path("refresh/", accounts.refresh),
    path("logout/", accounts.logout),
    path("google/", accounts.google_login),
    path("otp/request/", accounts.otp_request),
    path("otp/verify/", accounts.otp_verify),
    path("password/reset/", accounts.password_reset),
    path("password/reset/confirm/", accounts.password_reset_confirm),
]

me_patterns = [
    path("", accounts.me),
    path("role/", accounts.choose_role),
    path("password/", accounts.change_password),
    path("phone/request/", accounts.phone_link_request),
    path("phone/verify/", accounts.phone_link_verify),
    path("deactivate/", accounts.deactivate),
]

admin_patterns = [
    path("stats/", admin_api.stats),
    path("users/", admin_api.users),
    path("users/<uuid:pk>/toggle/", admin_api.user_toggle),
    path("verifications/", admin_api.verifications),
    path("place-claims/", admin_api.place_claims),
    path("reviews/", admin_api.reviews),
    path("reviews/<uuid:pk>/moderate/", admin_api.review_moderate),
    path("place-claims/<uuid:pk>/", admin_api.place_claim_decide),
    path("verifications/<uuid:pk>/", admin_api.verification_detail),
    path("verifications/<uuid:pk>/document/", admin_api.verification_document),
    path("companies/", admin_api.companies),
    path("companies/<uuid:pk>/suspend/", admin_api.company_suspend),
    path("listings/", admin_api.listings),
    path("listings/<uuid:pk>/moderate/", admin_api.listing_moderate),
    path("applications/", admin_api.applications),
    path("reports/", admin_api.reports),
    path("map-contributions/", contributions.admin_contributions),
    path("map-contributions/<uuid:pk>/decide/", contributions.admin_contribution_decide),
    path("reports/<uuid:pk>/resolve/", admin_api.report_resolve),
    path("audit-logs/", admin_api.audit_logs),
]

urlpatterns = [
    path("meta/", internships.meta),
    path("home/", internships.home),
    path("skills/suggest/", internships.skill_suggest),
    path("auth/", include(auth_patterns)),
    path("me/", include(me_patterns)),
    path("admin/", include(admin_patterns)),
    path("student/profile/", students.profile),
    path("student/profile/photo/", students.profile_photo),
    path("student/dashboard/", students.dashboard),
    path("student/saved/", students.saved),
    path("student/favourites/", saved_places.favourites),
    path("student/favourites/<slug:slug>/", saved_places.favourite_detail),
    path("student/lists/", saved_places.lists),
    path("student/lists/<uuid:pk>/", saved_places.list_detail),
    path("student/lists/<uuid:pk>/items/", saved_places.list_items),
    path("student/lists/<uuid:pk>/items/<int:item_id>/", saved_places.list_item_detail),
    path("lists/shared/<str:token>/", saved_places.shared_list),
    path("student/routes/", saved_places.routes),
    path("student/routes/<int:pk>/", saved_places.route_detail),
    path("resumes/<uuid:pk>/download/", students.resume_download),
    path("company/profile/", companies.profile),
    path("company/profile/logo/", companies.logo),
    path("company/verifications/", companies.verifications),
    path("company/dashboard/", companies.dashboard),
    path("company/analytics/", companies.analytics),
    path("company/branches/", companies.branches),
    path("company/profile/cover/", companies.cover),
    path("company/photos/", companies.photos),
    path("company/photos/<uuid:pk>/", companies.photo_detail),
    path("company/branches/<uuid:pk>/", companies.branch_detail),
    path("companies/map/", companies.map_companies),
    path("places/map/", companies.places_map),
    path("geo/search/", geo.search),
    path("geo/route/", geo.route),
    path("geo/reverse/", geo.reverse),
    path("geo/boundary/", geo.boundary),
    path("geo/weather/", geo.weather),
    path("geo/areas/", areas.area_shapes),
    path("geo/areas/coverage/", areas.area_coverage),
    path("geo/areas/<int:pk>/", areas.area_detail),
    path("geo/tiles/villages/", village_tiles.village_tiles_info),
    path("geo/tiles/villages/<int:z>/<int:x>/<int:y>.pbf", village_tiles.village_tile),
    path("geo/along-route/", along_route.along_route),
    path("geo/places/", places.search),
    path("geo/places/<int:pk>/", places.detail),
    path("geo/states/", places.state_list),
    path("geo/districts/", places.district_list),
    path("geo/amenities/", places.amenities),
    path("map/contributions/", contributions.contribute),
    path("map/contributions/mine/", contributions.my_contributions),
    path("status/data/", places.data_status),
    path("places/<uuid:pk>/", companies.place_detail),
    path("places/<uuid:pk>/claim/", companies.place_claim),
    path("companies/<slug:slug>/", companies.public_profile),
    path("companies/<slug:slug>/reviews/", company_reviews.company_reviews),
    path("reviews/<uuid:pk>/", company_reviews.review_detail),
    path("reviews/<uuid:pk>/helpful/", company_reviews.review_helpful),
    path("reviews/<uuid:pk>/report/", company_reviews.review_report),
    path("reviews/<uuid:pk>/response/", company_reviews.review_response),
    path("reviews/<uuid:pk>/photos/", contributions.review_photo_add),
    path("reviews/<uuid:pk>/photos/<int:photo_id>/", contributions.review_photo_delete),
    path("companies/<slug:slug>/report/", companies.report_company),
    path("interviews/<uuid:pk>/calendar.ics", interviews.ics),
    path("", include(router.urls)),
]
