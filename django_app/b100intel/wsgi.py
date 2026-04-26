"""b100intel/wsgi.py"""

import os
from django.core.wsgi import get_wsgi_application

os.environ.setdefault("DJANGO_SETTINGS_MODULE", "b100intel.settings")

application = get_wsgi_application()