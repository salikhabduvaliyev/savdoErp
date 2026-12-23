from django.urls import path

from . import views

urlpatterns = [
    path("status/", views.status_view),
    path("guide/", views.guide_view),
    path("settings/", views.settings_view),
    path("settings/check/", views.check_view),
    path("usage/", views.usage_view),
    path("conversations/", views.conversations_view),
    path("conversations/<int:pk>/", views.conversation_view),
    path("conversations/<int:pk>/messages/", views.send_view),
    path("runs/<int:pk>/", views.run_view),
    path("runs/<int:pk>/step/", views.step_view),
    path("runs/<int:pk>/cancel/", views.cancel_view),
    path("actions/", views.actions_view),
    path("actions/<int:pk>/confirm/", views.action_confirm_view),
    path("actions/<int:pk>/cancel/", views.action_cancel_view),
    path("actions/<int:pk>/update/", views.action_update_view),
]
