# Generate a Typed Client from the Canonical OpenAPI Spec

General Validation publishes its canonical OpenAPI 3.1 specification at:

```text
https://docs.generalvalidation.com/api/openapi.json
```

Generate types or a client directly from that URL instead of maintaining a hand-copied schema file. Always review contract changes before regenerating production clients.

## TypeScript (`openapi-typescript`)

`openapi-typescript` natively supports OpenAPI 3.1 and outputs zero-runtime type definitions (pair with [`openapi-fetch`](https://openapi-ts.dev/openapi-fetch/)):

```bash
npx openapi-typescript https://docs.generalvalidation.com/api/openapi.json -o src/gv-api.d.ts
```

Minimal usage with `openapi-fetch`:

```ts
import createClient from "openapi-fetch";
import type { paths } from "./gv-api";

const client = createClient<paths>({
  baseUrl: "https://api.generalvalidation.com",
  headers: {
    Authorization: `Bearer ${process.env.GV_ACCESS_TOKEN}`,
  },
});

const { data, error } = await client.GET("/api/v1/organization/access");
```

## C# / .NET (Microsoft Kiota)

[Microsoft Kiota](https://learn.microsoft.com/en-us/openapi/kiota/overview) generates strongly typed clients that integrate directly with `Azure.Identity` (`DefaultAzureCredential`):

```bash
kiota generate \
  --openapi https://docs.generalvalidation.com/api/openapi.json \
  --language CSharp \
  --class-name GeneralValidationClient \
  --namespace-name GeneralValidation.ApiClient \
  --output ./src/Generated
```

Kiota also supports `--language TypeScript`, `Python`, `Go`, and `Java`.

## Python (`openapi-python-client`)

Using [`uvx`](https://docs.astral.sh/uv/guides/tools/) (or `pipx run`):

```bash
uvx openapi-python-client generate \
  --url https://docs.generalvalidation.com/api/openapi.json \
  --output-path ./generated/gv-python-client
```

## Multi-language (`@openapitools/openapi-generator-cli`)

For any other target language supported by OpenAPI Generator:

```bash
npx @openapitools/openapi-generator-cli generate \
  -i https://docs.generalvalidation.com/api/openapi.json \
  -g <generator-name> \
  -o ./generated/gv-client
```

## Postman, Bruno, or Insomnia

Import `https://docs.generalvalidation.com/api/openapi.json` directly by URL to create an up-to-date collection with every v1 endpoint and schema. Configure Bearer authentication with an Entra token requested for scope `api://78d5d8af-9dd6-49dd-b06c-38c3a3c707af/.default`.
