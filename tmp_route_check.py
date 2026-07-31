from app.routes import public_destinations
from app.main import app

print('public_destinations routes:')
for i, route in enumerate(public_destinations.router.routes):
    print(i, route.path, getattr(route, 'methods', None), getattr(route.endpoint, '__name__', None))

print('\napp routes prefix /destinations:')
for i, route in enumerate(app.routes):
    if route.path.startswith('/destinations'):
        print(i, route.path, getattr(route, 'methods', None), getattr(route.endpoint, '__name__', None))
