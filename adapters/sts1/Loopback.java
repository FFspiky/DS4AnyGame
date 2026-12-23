package ds4anygame.sts1;

import java.io.IOException;
import java.net.InetAddress;
import java.net.InetSocketAddress;
import java.net.StandardProtocolFamily;
import java.nio.ByteBuffer;
import java.nio.channels.DatagramChannel;
import java.nio.charset.StandardCharsets;
import java.util.function.Consumer;

/** A single lazy IPv4 sender. Never waits for a listener or retries an old event. */
final class Loopback implements Consumer<String> {
    private DatagramChannel channel;
    private InetSocketAddress target;
    private long retryAt;

    @Override public void accept(String message) {
        try {
            if (channel == null) {
                if (retryAt != 0 && System.nanoTime() - retryAt < 0) return;
                InetAddress local = InetAddress.getByAddress(new byte[] {127, 0, 0, 1});
                target = new InetSocketAddress(local, 26761);
                channel = DatagramChannel.open(StandardProtocolFamily.INET);
                channel.configureBlocking(false);
                channel.bind(new InetSocketAddress(local, 0));
            }
            channel.send(ByteBuffer.wrap(message.getBytes(StandardCharsets.UTF_8)), target);
        } catch (IOException | RuntimeException ignored) {
            if (channel != null) {
                try { channel.close(); } catch (IOException ignoredClose) { }
                channel = null;
            }
            retryAt = System.nanoTime() + 5_000_000_000L;
        }
    }
}
