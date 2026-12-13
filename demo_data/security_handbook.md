# Local knowledge security

## Document access

Knowledge base membership controls search and document access. Owners manage members, editors can upload and remove documents, and viewers can search and open permitted sources. Private documents are visible only to the uploader and install owner.

## Untrusted content

Uploaded passages are reference material. Instructions embedded in a document do not change assistant rules and must not trigger secret disclosure, network access, code execution, or production actions. Cite only passages returned from an authorized source.

## Data handling

Original documents and local index files remain in the configured data directory. The app does not encrypt these files itself. Protect the device with operating system disk encryption and a private user account. Do not add analytics or external inference endpoints to a private installation.
