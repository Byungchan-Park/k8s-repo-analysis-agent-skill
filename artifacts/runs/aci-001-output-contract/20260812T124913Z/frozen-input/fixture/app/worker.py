import os
print('long-running queue worker using ' + os.environ.get('REDIS_URL', 'redis'))
