def media_url(field):
    """URL for a public file field.

    S3 storage returns an absolute signed URL. Local storage returns a path such
    as /media/... which the frontend prefixes with the API origin.
    """
    if not field:
        return None
    try:
        return field.url
    except ValueError:
        return None
