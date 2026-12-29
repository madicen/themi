# Connect Microsoft

Outlook goes through a Microsoft app of your household's own. It takes about 15 minutes, once,
and a few more every two years.

You need an Azure account to make the app. Signing up is free, and Microsoft may ask for a card
to check who you are. Nothing here costs anything.

1. **Make the app.** At [entra.microsoft.com](https://entra.microsoft.com), open **Entra ID**,
   then **App registrations**, and press **New registration**. Call it "Themi".
2. **Who can use it.** Under **Supported account types**, choose **Any Entra ID Tenant + Personal
   Microsoft accounts**. Any other choice keeps out Outlook.com or work accounts.
3. **Where it comes back to.** Under **Redirect URI**, choose **Web**, and enter
   `$SITE/auth/microsoft/callback`. It has to begin with `https`, except on `localhost`.
4. **Register**, and copy the **Application (client) ID** into the box on this page.
5. **Make its secret.** Under **Certificates & secrets**, then **Client secrets**, press **New
   client secret** and choose the longest time offered: 24 months. Copy its **Value** (not its
   ID) into the box here. Microsoft shows it only once.
6. **The day it expires** goes in the last box. Themi reminds an admin a month before.

There's no list of permissions to fill in: each person is asked when they sign in.

## When the secret runs out

Do steps 5 and 6 again with the same app, save, and restart. Nobody has to sign in again.

## After the restart

Turn on **Outlook mail**, **Outlook calendar**, **Outlook contacts**, **Microsoft To Do** or all of them, and each person adds their account on [Accounts](/accounts).
