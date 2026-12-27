# Independently packaged provider

This is an example, not installed by default. Install with `pip install ./examples/provider_plugin`,
include `team_http` in `DAVINCI_ALLOWED_PLUGINS`, and restart the gateway. For a deployed release, install
the reviewed, pinned package in the image instead. Register a model with `provider: team_http` and
`plugin_version: "1"`. Its options follow the built-in HTTP schema; its endpoint must return a JSON
object containing `prediction`. The gateway records the normalized prediction as the output.

Extension code has gateway process privileges. Only install trusted, reviewed packages; registration
files cannot select arbitrary Python imports or install packages. Independent container implementations
can instead expose the same HTTP contract and keep their dependencies outside the gateway.
