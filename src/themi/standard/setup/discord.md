# Set up Themi's Discord bot

Each person talks to Themi in a direct message, and one channel of your server can be the
family group. Themi connects out to Discord, so it needs no public address. It takes about ten
minutes, and it's free.

Discord only lets a bot write to people it shares a server with. So your household needs a
Discord server that Themi and everyone who uses it are in. A new, private one is fine.

## Make the bot

1. In Discord, make a server for the household (the **+** in the server list), or pick one you
   have. Invite the people who'll use Themi.
2. Go to the [developer portal](https://discord.com/developers/applications), choose
   **New Application**, and name it Themi.
3. Under **Installation**, set the install link to **None** and save. Then under **Bot**, turn
   **Public Bot** off, so only you can add it to a server.
4. Leave everything under **Privileged Gateway Intents** off. Themi doesn't need them, and
   without them it can't read what you write to each other.
5. Still under **Bot**, choose **Reset Token**, and copy the token.
6. Paste it here, save, and press **Test**. It gives you a link: open it, and add Themi to your
   server. **Test** then says which server it's in.

Keep the token private: anyone with it can speak as your bot. What people and Themi say to each
other there is kept by Discord too, as with any chat app.

## After the restart

Each person finds Themi in the server's member list and sends it a direct message with their
code from the [Family page](/family). If Themi can't write to someone, they need **Direct
Messages** on, in the server's privacy settings on their own Discord.

## The family group

In the channel that should be the group, an admin sends `/familygroup`. A private channel works
if Themi is added to it. There Themi sees only commands, messages that mention it, and replies
to it. `/familygroup off` unlinks it.
