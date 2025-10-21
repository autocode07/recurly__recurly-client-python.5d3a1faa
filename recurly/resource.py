from pydoc import locate
import datetime
from datetime import timezone
import recurly
import json
import platform
from .response import Response

# TODO - more resilient parsing

DT_FORMAT = "%Y-%m-%dT%H:%M:%S%z"
major, minor, patch = platform.python_version_tuple()
# For versions 3.6 and prior, timezone queries will return "None"
# instead of "UTC"
if major <= "3" and minor <= "6":
    DT_FORMAT = "%Y-%m-%dT%H:%M:%SZ"


class Resource:
    """Class representing a server-side object in Recurly"""

    # Allows us to override resource location for testing
    locator = lambda class_name: locate("recurly.resources.%s" % class_name)

    @classmethod
    def cast_file(cls, response):
        klass = cls.locator("BinaryFile")
        resource = klass()
        setattr(resource, "data", response.body)
        return resource

    @classmethod
    def cast_error(cls, response):
        json_body = json.loads(response.body.decode("utf-8"))

        error_json = json_body["error"]
        error_json["object"] = "error"
        error = cls.cast_json(error_json, response=response)
        error_type = error.type
        name_parts = error_type.split("_")
        class_name = "".join(x.title() for x in name_parts)
        if not class_name.endswith("Error"):
            class_name += "Error"
        klass = locate("recurly.errors.%s" % class_name)
        msg = error.message + ". Recurly Request Id: " + response.request_id
        # Use a specific error class if we can find one, else
        # fall back to a generic ApiError
        if klass:
            return klass(msg, error)
        else:
            return recurly.ApiError(msg, error)

    @classmethod
    def cast_json(cls, properties, class_name=None, response=None):
        """Casts a dict of properties into a Recurly Resource"""
        if not properties:
            return None
    
        # Determine the class name
        if class_name is None:
            class_name = properties.get("object")
    
        if class_name is None:
            # Default to generic Resource if no class name found
            klass = Resource
        else:
            # Convert snake_case to PascalCase for class names
            name_parts = class_name.split("_")
            pascal_case_name = "".join(x.title() for x in name_parts)
            klass = cls.locator(pascal_case_name)
            if klass is None:
                klass = Resource
    
        # Create instance
        resource = klass()
    
        # Set properties
        for key, value in properties.items():
            if value is None:
                setattr(resource, key, None)
            elif isinstance(value, dict):
                # Recursively cast nested objects
                nested_resource = cls.cast_json(value, response=response)
                setattr(resource, key, nested_resource)
            elif isinstance(value, list):
                # Handle arrays - cast each item if it's a dict
                cast_list = []
                for item in value:
                    if isinstance(item, dict):
                        cast_item = cls.cast_json(item, response=response)
                        cast_list.append(cast_item)
                    else:
                        cast_list.append(item)
                setattr(resource, key, cast_list)
            elif isinstance(value, str) and key.endswith("_at"):
                # Parse datetime strings
                try:
                    dt = datetime.datetime.strptime(value, DT_FORMAT)
                    # Ensure timezone info is present
                    if dt.tzinfo is None:
                        dt = dt.replace(tzinfo=timezone.utc)
                    setattr(resource, key, dt)
                except ValueError:
                    # If parsing fails, just set the string value
                    setattr(resource, key, value)
            else:
                # Set primitive values directly
                setattr(resource, key, value)
    
        # Store response metadata if provided
        if response:
            setattr(resource, "_Resource__response", response)
    
        return resource

    def __repr__(self):
        return str(vars(self))

    def get_response(self):
        """
        Returns
        -------
        Response
            The metadata about the response from the recurly server
        """
        return self.__response


class Empty(Resource):
    """A special resource that represents an empty response"""

    pass


class Page(Resource):
    """A special resource that represents a single page of data

    Attributes
    ----------

    has_more : bool
        True if there is another page of data available
    next : str
        The relative path to the next page of data
    data : :obj:`list` of :obj:`Resource`
        The list of data for this page. The data will be the requested type of Resource.
    """

    def __init__(self, properties):
        vars(self).update(properties)
