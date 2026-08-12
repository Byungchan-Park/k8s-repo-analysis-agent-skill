# Ordered catalog service

The production catalog service remains running to serve catalog requests. It requires stable replica identity and ordered startup and shutdown because each replica coordinates durable local catalog state with its peers.
