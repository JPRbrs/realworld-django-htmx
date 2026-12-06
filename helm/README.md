# Deploy RealWorld Django to EKS with Argo CD

Point the Argo CD Application at this repository and set its source path to
`helm`. Use the same name for the Application and Helm release so Argo CD's
instance label matches the Service and Deployment selectors. Create or select
the destination namespace, then supply environment-specific Helm values through
the Application. Track `main` and enable automated sync to deploy published
digests as the release workflow commits them. Leave the image repository and
digest sourced from the chart values to pick up those updates.
[Argo CD Helm configuration](https://argo-cd.readthedocs.io/en/stable/user-guide/helm/)

## Environment values

| Value | Set it to |
| --- | --- |
| `image.repository`, `image.digest`, `image.tag` | CI sets the GHCR repository and immutable digest. The chart uses the tag when the digest is empty. |
| `image.pullSecrets` | For a private registry, pass existing Kubernetes Secret references such as `[{ name: ghcr-pull }]`. Both the app and migration Job use them. |
| `app.host` | The DNS hostname that points to the external ALB. Django also uses it for the pod readiness probe. |
| `app.trustAlbHttps` | Set to `true` when the external ALB terminates HTTPS. Enables Django's forwarded-protocol handling and secure session and CSRF cookies. |
| `service.nodePort` | The fixed backend port used by the external target group. Defaults to `30080`. Choose an available NodePort if that port is in use, and set the target group to match. |
| `serviceAccount.roleArn` | An IAM role whose OIDC trust policy allows `system:serviceaccount:<namespace>:<release>` to assume it, with audience `sts.amazonaws.com`. |
| `externalSecret.storeRef` | An existing AWS Secrets Manager `ClusterSecretStore`, or a `SecretStore` in the application's namespace. Its ESO identity needs read access to the named remote secret and decrypt access if it uses a customer-managed KMS key. |
| `externalSecret.remoteKey` | The Secrets Manager secret ID containing the two JSON properties below. |

## External ALB

The infrastructure repository owns the ALB, listeners, ACM certificate, DNS,
target group and worker security group rules. Configure the target group with
EC2 instance targets and forward HTTP to `service.nodePort` on the registered
EKS worker nodes. Set the target group's health check to HTTP `/login` on
the traffic port with a success code of `200`. Keep target registration in
sync as workers are added or replaced.

The Service routes traffic to local ready pods. Nodes without one are expected
to fail ALB health checks. The ALB sends the target node's private IP in its
health-check Host header, so each pod allows its own node IP alongside the
configured DNS name.
[AWS health check Host header](https://docs.aws.amazon.com/elasticloadbalancing/latest/application/load-balancer-troubleshooting.html)

For HTTPS, configure the certificate and HTTP-to-HTTPS redirect in the
infrastructure repository, then set `app.trustAlbHttps: true` in the chart.
Restrict the NodePort ingress rule on the workers to the ALB security group
used for backend traffic so clients cannot bypass the trusted proxy.
[Django proxy settings](https://docs.djangoproject.com/en/5.2/ref/settings/#secure-proxy-ssl-header)

If Argo CD previously synced the chart's Ingress, prune that resource when
syncing this version after confirming the external ALB is serving the app.

## AWS credentials

Configure the named IAM role for the AWS APIs used by the workload. ESO reads
Secrets Manager using the identity configured in its store.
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
parameters such as `sslmode`. Use credentials compatible with this parser
and verify database TLS before production. If the installed ESO CRD serves a
different API version, set `externalSecret.apiVersion` to that version.

## Migration Job

The Job is opt-in. For a fresh database or a release that needs schema changes,
set `migrations.enabled: true` and supply a new DNS-label-compatible
`migrations.runId` for the intended execution. Sync the Application with that
release's image. The ServiceAccount and ExternalSecret are applied first. The
Job pod waits for the generated Secret, and Argo CD waits for the Job to
succeed before applying the Deployment. A failed Job blocks that rollout.
[Argo CD sync waves](https://argo-cd.readthedocs.io/en/stable/user-guide/sync-waves/)

After success, disable the Job in the desired values and prune the completed Job
on a subsequent sync. Its pod template is immutable, so use a new run ID for a
retry or a new image. Serialize migration runs and use schema changes compatible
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
