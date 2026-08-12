import os
print('long-running HTTP API on 8000 using ' + os.environ.get('REDIS_URL', 'redis'))
