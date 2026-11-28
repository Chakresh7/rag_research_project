from app.main import app


def test_upload_schema_uses_binary_multipart_files():
    schema = app.openapi()
    request_body = schema["paths"]["/api/v1/documents/upload"]["post"]["requestBody"]
    body_schema_ref = request_body["content"]["multipart/form-data"]["schema"]["$ref"]
    body_schema_name = body_schema_ref.rsplit("/", 1)[-1]
    file_schema = schema["components"]["schemas"][body_schema_name]["properties"]["files"]

    assert schema["openapi"] == "3.0.3"
    assert file_schema["type"] == "array"
    assert file_schema["items"] == {"type": "string", "format": "binary"}
