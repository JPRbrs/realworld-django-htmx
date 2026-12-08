# Deploy RealWorld Django to EKS with Argo CD

Point the Argo CD Application at this repository and set its source path to
`helm`. Use the same name for the Application and Helm release so Argo CD's
instance label matches the Service and Deployment selectors. Create or select
the destination namespace, then add `values-dev.yaml` to
`spec.source.helm.valueFiles` for dev. Track `main` and enable automated
sync to deploy the image digest committed in that file.
[Argo CD Helm configuration](https://argo-cd.readthedocs.io/en/stable/user-guide/helm/)

## Environment values

| Value | Set it to |
| --- | --- |
| `image.repository`, `image.digest`, `image.tag` | CI sets the GHCR repository and immutable digest. The chart uses the tag when the digest is empty. |
| `image.pullSecrets` | For a private registry, pass existing Kubernetes Secret references such as `[{ name: ghcr-pull }]`. Both the app and migration Job use them. |
| `app.host` | The hostname in the Ingress rule and app DNS record. Django also uses it for the pod readiness probe. |
| `app.requireDatabaseTls` | Set to `true` to require PostgreSQL TLS in both the Deployment and migration Job. Dev enables it. |
| `app.trustAlbHttps` | Set to `true` when the ALB terminates HTTPS. Enables Django's forwarded-protocol handling and secure session and CSRF cookies. |
| `app.trustCloudFrontHttps` | Set to `true` once the ALB listener is restricted to CloudFront and the distribution forwards `CloudFront-Forwarded-Proto`. This selects the CloudFront viewer protocol for Django's HTTPS and secure cookies. |
| `service.type` | Use `ClusterIP` with ALB IP targets. The chart default is `NodePort`. |
| `service.port` | The Service port referenced by the Ingress. Defaults to `80`. |
| `service.nodePort` | The port allocated when the Service uses `NodePort`. Defaults to `30080`. |
| `ingress.enabled`, `ingress.className`, `ingress.annotations` | Enable the chart's Ingress and supply the IngressClass and controller annotations. The dev values use an internal ALB with IP targets. |
| `serviceAccount.roleArn` | An optional IAM role for AWS calls from the workload. Dev leaves this empty because ESO reads AWS Secrets Manager using its own identity. |
| `externalSecret.storeRef` | An existing AWS Secrets Manager `ClusterSecretStore`, or a `SecretStore` in the application's namespace. Its ESO identity needs read access to the named remote secret and decrypt access if it uses a customer-managed KMS key. |
| `externalSecret.remoteKey` | The Secrets Manager secret ID containing the two JSON properties below. |

## Application Ingress

With the AWS Load Balancer Controller installed in EKS, enable the Ingress in
the chart as shown in [the dev values](values-dev.yaml). The controller creates
and manages the ALB, listeners, target group, and target registration. Keep
each app in its own implicit Ingress group by omitting the `group.name`
annotation. IP targets send traffic directly to the pods using the Service's
target port. [AWS EKS ALB configuration](https://docs.aws.amazon.com/eks/latest/userguide/alb-ingress.html)

The dev values start with `realworld.invalid` while the public HTTPS endpoint
is provisioned. At cutover, use the distribution's assigned hostname for
`app.host`, pin the image that supports `app.trustCloudFrontHttps`, and enable
that setting. The manifest below shows the equivalent routing for a
configured hostname with the release and namespace both named `realworld`. Use
`internal` for a private ALB and `internet-facing` for a public ALB.

```yaml
apiVersion: networking.k8s.io/v1
kind: Ingress
metadata:
  name: realworld
  namespace: realworld
  annotations:
    alb.ingress.kubernetes.io/scheme: internal
    alb.ingress.kubernetes.io/target-type: ip
    alb.ingress.kubernetes.io/healthcheck-path: /static/images/conduit-logo.svg
spec:
  ingressClassName: alb
  rules:
    - host: realworld.example.com
      http:
        paths:
          - path: /
            pathType: Prefix
            backend:
              service:
                name: realworld
                port:
                  number: 80
```

ALB health checks use the pod IP in the Host header. WhiteNoise serves the
bundled logo before Django checks the hostname. The pod readiness probe still
checks `/login` with `app.host`. [AWS health check Host header](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-troubleshooting.html)

For HTTPS, set `alb.ingress.kubernetes.io/certificate-arn` to an ACM certificate
ARN that covers `app.host`. Set `alb.ingress.kubernetes.io/listen-ports` to
`'[{"HTTP":80},{"HTTPS":443}]'` and `alb.ingress.kubernetes.io/ssl-redirect`
to `'443'`. Set `app.trustAlbHttps: true` when only the trusted ALB can reach
the Django backend. [Controller Ingress annotations](https://kubernetes-sigs.github.io/aws-load-balancer-controller/latest/guide/ingress/annotations/)

After sync, get the ALB address with `kubectl -n realworld get ingress realworld`
and point the app's DNS record at that hostname. When replacing an existing
ALB, verify healthy targets and app access through the new ALB before
retiring the old one. Delete the Ingress and wait for its ALB to be removed
before tearing down the controller or cluster.

## AWS credentials

ESO reads Secrets Manager using the identity configured in its store. If the
workload itself needs AWS API access, set the ServiceAccount role to match
its IRSA trust policy.
[IRSA trust setup](https://docs.aws.amazon.com/eks/latest/userguide/associate-service-account-role.html)
[ESO AWS Secrets Manager provider](https://external-secrets.io/latest/provider/aws-secrets-manager/)

### Secret payload

Store the actual values in Secrets Manager. This example uses dummy values.

```json
{
  "DATABASE_URL": "postgresql://realworld:ExamplePassword123@db.example.internal:5432/realworld",
  "SECRET_KEY": "replace-with-a-random-django-signing-key"
}
```

ESO creates the Kubernetes Secret `<release>-env`. The app and migration Job
read both properties as environment variables. Restart the Deployment after a
credential rotation so new pods pick up the updated values. The current Django
settings parse the URL without decoding escaped credentials or applying query
parameters such as `sslmode`. Use credentials compatible with this parser and
set `app.requireDatabaseTls` to require TLS through libpq. Match
`externalSecret.apiVersion` to the version served by the installed ESO CRD.

## Migration Job

The Job is opt-in. For a fresh database or a release that needs schema changes,
set `migrations.enabled: true` and supply a new DNS-label-compatible
`migrations.runId` for the intended execution. Sync the Application with that
release's image. The ServiceAccount and ExternalSecret are applied first. The
Job pod waits for the generated Secret, and Argo CD waits for the Job to
succeed before applying the Deployment. A failed Job blocks that rollout.
[Argo CD sync waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/)

Dev keeps the completed Job until the next successful rollout prunes it. Its
pod template is immutable, so use a new run ID for a retry or a new image.
Serialize migration runs and use schema changes compatible
with any replicas still serving the previous release during an upgrade.

To check the run:

```sh
kubectl -n <namespace> logs job/<release>-migrate-<runId>
```

## Build the image

Fetch the repository submodule before building the image so it includes the
bundled CSS and images. The Dockerfile collects those assets during the build.
The Deployment uses the image's Gunicorn command, and WhiteNoise serves the
collected assets with `DEBUG=False`.

Consider separate PostgreSQL roles for migrations and runtime so the
application does not need schema modification privileges.
