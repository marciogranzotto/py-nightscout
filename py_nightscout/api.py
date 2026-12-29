"""A library that provides a Python interface to Nightscout"""
import hashlib
from typing import Any, Callable, Optional

import dateutil.parser
from aiohttp import (
    ClientPayloadError,
    ClientResponseError,
    ClientSession,
    ClientTimeout,
)
from .models import SGV, ProfileDefinitionSet, ServerStatus, Treatment, DeviceStatus


class Api(object):
    """A python interface into Nightscout

    Example usage:
      To create an instance of the nightscout.Api class, with no authentication:
        >>> import nightscout
        >>> api = nightscout.Api('https://yournightscoutsite.herokuapp.com')
      To use authentication, instantiate the nightscout.Api class with your
      api secret:
        >>> api = nightscout.Api('https://yournightscoutsite.herokuapp.com', api_secret='your api secret')
      To fetch recent sensor glucose values (SGVs):
        >>> entries = api.get_sgvs()
        >>> print([entry.sgv for entry in entries])
    """

    def __init__(
        self,
        server_url: str,
        api_secret: Optional[str] = None,
        session: Optional[ClientSession] = None,
        timeout: Optional[ClientTimeout] = None,
    ):
        """Instantiate a new Api object."""
        self.server_url = server_url.strip("/")
        self._api_kwargs = {"headers": self.request_headers(api_secret)}
        if timeout:
            self._api_kwargs["timeout"] = timeout
        self._session = session

    def request_headers(self, api_secret: Optional[str] = None):
        headers = {"Content-Type": "application/json", "Accept": "application/json"}
        if api_secret:
            if api_secret.startswith("token="):
                headers["api-secret"] = api_secret
            else:
                headers["api-secret"] = hashlib.sha1(api_secret.encode("utf-8")).hexdigest()
        return headers

    async def get_sgvs(self, params={}) -> [SGV]:
        """Fetch sensor glucose values
        Args:
          params:
            Mongodb style query params. For example, you can do things like:
                get_sgvs({'count':0, 'find[dateString][$gte]': '2017-03-07T01:10:26.000Z'})
        Returns:
          A list of SGV objects
        """
        json = await self.__get("/api/v1/entries/sgv.json")

        return [SGV.new_from_json_dict(x) for x in json]

    async def get_server_status(self, params={}) -> ServerStatus:
        """Fetch server status
        Returns:
          The current server status
        """
        json = await self.__get("/api/v1/status.json")

        return ServerStatus.new_from_json_dict(json)

    async def get_treatments(self, params={}) -> [Treatment]:
        """Fetch treatments
        Args:
          params:
            Mongodb style query params. For example, you can do things like:
                get_treatments({'count':0, 'find[timestamp][$gte]': '2017-03-07T01:10:26.000Z'})
        Returns:
          A list of Treatments
        """

        json = await self.__get("/api/v1/treatments.json")

        return [Treatment.new_from_json_dict(x) for x in json]

    async def get_profiles(self, params={}) -> [ProfileDefinitionSet]:
        """Fetch profiles
        Args:
          params:
            Mongodb style query params. For example, you can do things like:
                get_profiles({'count':0, 'find[startDate][$gte]': '2017-03-07T01:10:26.000Z'})
        Returns:
          ProfileDefinitionSet
        """
        json = await self.__get("/api/v1/profile.json")
        return ProfileDefinitionSet.new_from_json_array(json)

    async def get_devices_status(self, params={}) -> [DeviceStatus]:
        """Fetch devices status
        Args:
          params:
            Mongodb style query params. For example, you can do things like:
                get_profiles({'count':0, 'find[startDate][$gte]': '2017-03-07T01:10:26.000Z'})
        Returns:
          ProfileDefinitionSet
        """
        json = await self.__get("/api/v1/devicestatus.json")
        return [DeviceStatus.new_from_json_dict(x) for x in json]

    async def get_latest_devices_status(self, params={}) -> [DeviceStatus]:
        """Fetch devices status
        Args:
          params:
            Mongodb style query params. For example, you can do things like:
                get_profiles({'count':0, 'find[startDate][$gte]': '2017-03-07T01:10:26.000Z'})
        Returns:
          ProfileDefinitionSet
        """
        results = await self.get_devices_status(params)
        grouped = dict()
        for entry in results:
            grouped.setdefault(entry.device, []).append(entry)
        output = dict()
        for device_name in grouped:
            entries = grouped[device_name]
            entries.sort(key=lambda x: x.created_at, reverse=True)
            output[device_name] = entries[0]
        return output

    async def post_treatments(self, treatments: [dict]) -> [Treatment]:
        """Create treatments
        Args:
          treatments:
            A list of treatment dicts in Nightscout format. For example:
                post_treatments([{'eventType': 'Meal Bolus', 'carbs': 30,
                                  'enteredBy': 'py-nightscout',
                                  'created_at': '2017-03-07T09:38:35Z'}])
            Every treatment needs a `created_at` in ISO 8601 with a
            timezone. All entries are checked before anything is sent, so
            one bad entry stops the whole batch.
            Writing requires an api_secret (or a token) with the
            `api:treatments:create` permission. The server also checks
            `api:treatments:read` on every treatments route.

        How the server handles writes:
          - A matching `identifier` or `_id` replaces the stored record.
            Without those or a client ID, so does the same `created_at` +
            `eventType` + `carbs` + `insulin`, so two notes with the same
            timestamp overwrite each other.
          - If an entry has an `eventTime`, the server uses it instead of
            `created_at`. It is not checked here, so leave it out or make
            sure it has a timezone too.
          - If a batch fails part way, the earlier entries stay stored.
          - `carbs` or `insulin` that is not a number (like "30g") is
            dropped without an error.
          - `preBolus` creates two records and moves the carbs to the
            second, so post_treatment returns the one without carbs.
          - This library does not retry. A caller who retries should resend
            the same `created_at` so the server replaces instead of adding.
          - Redirects are refused: a redirected POST either turns into a GET
            (reporting success without writing) or resends the api secret
            to the redirect target.
        Returns:
          A list of the created Treatments, as stored by the server
        Raises:
          ValueError: a treatment has no valid `created_at` with a timezone
          ClientResponseError: the server answered with an error or redirect
        """
        for treatment in treatments:
            self._require_created_at(treatment)
        json = await self.__post("/api/v1/treatments", treatments)

        return [Treatment.new_from_json_dict(x) for x in json]

    async def post_treatment(self, treatment: dict) -> Treatment:
        """Create a single treatment
        Args:
          treatment:
            A treatment dict in Nightscout format, see post_treatments.
        Returns:
          The created Treatment, as stored by the server. If the server
          stores more than one (e.g. when `preBolus` is set), only the
          first is returned; use post_treatments to get all.
        Raises:
          ClientPayloadError: the server accepted the request but returned
            no treatment, so it may or may not have been stored
          See post_treatments for the other errors.
        """
        treatments = await self.post_treatments([treatment])
        if not treatments:
            raise ClientPayloadError("Nightscout did not return the created treatment")
        return treatments[0]

    @staticmethod
    def _require_created_at(treatment: dict) -> None:
        """Raise ValueError unless created_at is ISO 8601 with a timezone.

        Without it the server silently uses its current time (or its own
        timezone), so a retry would store a duplicate treatment.
        """
        try:
            created_at = dateutil.parser.isoparse(treatment.get("created_at"))
        except (TypeError, ValueError):
            created_at = None
        if created_at is None or created_at.tzinfo is None:
            raise ValueError("created_at must be an ISO 8601 time with a timezone")

    async def __get(self, path):
        async def get(session: ClientSession):
            async with session.get(
                f"{self.server_url}{path}", **self._api_kwargs
            ) as response:
                response.raise_for_status()
                return await response.json()

        return await self.__call(get)

    async def __post(self, path, payload):
        async def post(session: ClientSession):
            async with session.post(
                f"{self.server_url}{path}",
                json=payload,
                allow_redirects=False,
                **self._api_kwargs,
            ) as response:
                if 300 <= response.status < 400:
                    raise ClientResponseError(
                        response.request_info,
                        response.history,
                        status=response.status,
                        message="Refusing to follow a redirect on POST",
                        headers=response.headers,
                    )
                response.raise_for_status()
                return await response.json()

        return await self.__call(post)

    async def __call(self, handler: Callable[[ClientSession], Any]):
        if not self._session:
            async with ClientSession() as request_session:
                return await handler(request_session)
        else:
            return await handler(self._session)
