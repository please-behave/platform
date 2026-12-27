# Automatic updates

Renovate and Dependabot both follow the tags of the [platform versions](versions.md). They never propose the version of a single component.

## Renovate

Add the preset of this repository to your configuration:

```json
{ "extends": ["config:recommended", "github>please-behave/platform//renovate/operators"] }
```

It puts all four images into one pull request with the release notes of the platform. A new major version waits for a click in the dependency dashboard, because it needs [the last version before it](update.md#a-new-major-version). The preset also sets `minimumReleaseAgeBehaviour`: the registry names no dates, and with a waiting time for all your packages the updates would otherwise never appear.

Renovate looks for images in Compose files and Dockerfiles. For Kubernetes, tell it where your files are:

```json
{ "kubernetes": { "managerFilePatterns": ["/^deploy/.+\\.yaml$/"] } }
```

## Dependabot

```yaml
version: 2
updates:
  - package-ecosystem: docker-compose # Kubernetes: docker
    directory: /
    schedule:
      interval: weekly
      day: tuesday
    groups:
      please-behave:
        patterns: ["please-behave/*"]
    ignore:
      - dependency-name: "please-behave/*"
        update-types: ["version-update:semver-major"]
```

- Dependabot leaves an image on its older tag when its content did not change. That does no harm: your platform version is the highest of the four.
- It does not tell you about a new major version with this configuration. Subscribe to the [releases](https://github.com/please-behave/platform/releases).

## Other runtimes

Neither tool reads the task definitions of AWS ECS. Subscribe to the releases and change the four tags yourself. Write complete image names into your files: both tools skip a version that comes from a variable.
