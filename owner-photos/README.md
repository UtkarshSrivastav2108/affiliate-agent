# Owner photos inbox

Put your own photos of the exact product here, named by the product's ASIN:

    B0C5MT21KB.jpg        (first photo is used; extra shots: B0C5MT21KB-2.jpg)

Then run (or wait for the morning run on this laptop):

    python3 scripts/image_library.py owner-import
    # or one photo from anywhere:
    python3 scripts/image_library.py owner-add B0C5MT21KB ~/Desktop/ganesha.jpg

What happens automatically: the ASIN is checked against the catalogue, the photo is checked (real image, at least
500 px on the short side, not blank), turned upright, ALL metadata (including GPS location) is removed, and two clean
copies are saved: one for the website, one for videos. The product's "Similar item" photo is replaced and the product
becomes "exact photo" on every page and in videos. The original moves to owner-photos/processed/ and is never
committed (this folder is git-ignored). Result: reports/owner-photos.md. Then commit + push as usual.

Use .jpg, .png or .webp (iPhone HEIC: share/export as JPG). Find an ASIN on the product page URL: /p/<asin>.html.
