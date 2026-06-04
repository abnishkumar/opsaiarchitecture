# Security FAQ

**Q: How is customer data encrypted?**
At rest with AES-256, in transit with TLS 1.3. Keys are rotated quarterly
and managed by AWS KMS.

**Q: Do you support SSO?**
Yes — SAML 2.0 and OIDC. SCIM provisioning is available on Enterprise tier.

**Q: Where is data stored?**
Primary region is us-east-1 with warm replica in us-west-2. EU customers
are routed to eu-west-1.

**Q: Are you SOC 2 compliant?**
Yes — SOC 2 Type II report is available under NDA. Request via
compliance@acme.example.com.
