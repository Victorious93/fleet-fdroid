# Victorious Fleet Extras

Separate F-Droid feed for the public, prerelease builds of VictorSuite, VictorLink64, and Victor Zombies. It does not replace or modify the [original Fleet feed](https://github.com/Victorious93/fleet-fdroid). No APK is compiled or re-signed here. Package, version code, SHA-256, and APK signer must match `releases.json`.

VictorSuite uses Android package `com.termux`. It cannot update an installation with a different signer. VictorLink64 and Victor Zombies are test releases; inclusion is not a claim of device verification.

## First publishing setup (repository owner)

1. Create a separate public repository named `Victorious93/fleet-fdroid-extras`. Copy this folder’s **contents** to its default branch, including `.github`.
2. In the new repository only, enable GitHub Pages with **GitHub Actions** as the source. Do not change the original repo’s settings.
3. On your own computer, generate a new, dedicated RSA PKCS12 keystore with the alias `fleetextras` and retain an encrypted backup. Use an independently generated password. Add its base64 bytes as GitHub Actions secret `EXTRAS_KEYSTORE_B64`, and the password as `EXTRAS_KEYSTORE_PASS`. Use the same store/key password for PKCS12. Do not reuse or rotate the original Fleet key. Do not put the key or password in Git, chat, issue comments, or build logs.
4. Set the new repository Actions variable `EXTRAS_FINGERPRINT` to the corresponding signing certificate’s uppercase SHA-256 with no colons. It is a public certificate fingerprint, not a secret.
5. Run **Publish verified F-Droid Extras**. Verify the signed `repo/entry.jar` and the three app packages before sharing an install link. The expected repository base URL after Pages publishes is `https://victorious93.github.io/fleet-fdroid-extras/repo`. Do not advertise it as live before verification.

Run `python3 -m unittest discover -s tests -v` to check the pin and staging logic. For updates, review and verify new upstream APKs, revise the pinned manifest, and dispatch another build. Unexpected package names, APK signers, digests, extra apps, or an oversized site cannot publish.
