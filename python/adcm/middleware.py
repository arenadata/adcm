# Licensed under the Apache License, Version 2.0 (the "License");
# you may not use this file except in compliance with the License.
# You may obtain a copy of the License at
#
#      http://www.apache.org/licenses/LICENSE-2.0
#
# Unless required by applicable law or agreed to in writing, software
# distributed under the License is distributed on an "AS IS" BASIS,
# WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
# See the License for the specific language governing permissions and
# limitations under the License.

from collections.abc import Callable

from django.conf import settings
from django.http import HttpRequest, HttpResponseBase
from typing_extensions import Self


class SecureSessionCookieMiddleware:
    """Add the `Secure` attribute to the session cookie when the request is served over HTTPS."""

    def __init__(self: Self, get_response: Callable[[HttpRequest], HttpResponseBase]) -> None:
        self.get_response = get_response

    def __call__(self: Self, request: HttpRequest) -> HttpResponseBase:
        response = self.get_response(request)

        session_cookie = response.cookies.get(settings.SESSION_COOKIE_NAME)
        # Only add the attribute: a cookie already marked Secure via
        # SESSION_COOKIE_SECURE must not lose it on an HTTP request.
        if session_cookie is not None and request.is_secure():
            session_cookie["secure"] = True

        return response
