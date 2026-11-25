FROM ghcr.io/sagernet/sing-box:latest

COPY entrypoint.sh /usr/local/bin/singbox-entrypoint.sh
RUN sed -i 's/\r$//' /usr/local/bin/singbox-entrypoint.sh && \
    chmod +x /usr/local/bin/singbox-entrypoint.sh

EXPOSE 7890 9090

ENTRYPOINT ["/usr/local/bin/singbox-entrypoint.sh"]
