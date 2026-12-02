from rest_framework.response import Response


def ok(data=None, *, status=200, meta=None):
    body = {'data': data}
    if meta:
        body['meta'] = meta
    return Response(body, status=status)


def error(detail='Request failed.', *, status=400, errors=None, code=''):
    return Response({'detail': detail, 'errors': errors or {}, 'code': code},
                    status=status)