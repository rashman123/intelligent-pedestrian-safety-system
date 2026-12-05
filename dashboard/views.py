from django.http import (
    StreamingHttpResponse,
    JsonResponse
)
from django.shortcuts import render

from control.system_engine import (
    start_system,
    snapshot,
    video_stream
)


def index(request):
    start_system()
    return render(request, "dashboard/index.html")


def video_feed(request):
    start_system()

    response = StreamingHttpResponse(
        video_stream(),
        content_type=(
            "multipart/x-mixed-replace; boundary=frame"
        )
    )

    response["Cache-Control"] = "no-store"
    return response


def live_data(request):
    start_system()
    response = JsonResponse(snapshot())
    response["Cache-Control"] = "no-store"
    return response
