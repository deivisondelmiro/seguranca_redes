# Forward proxy Squid da LAN.
export http_proxy="http://10.0.1.20:3128"
export https_proxy="http://10.0.1.20:3128"
export HTTP_PROXY="$http_proxy"
export HTTPS_PROXY="$https_proxy"
export no_proxy="localhost,127.0.0.1,10.0.1.1,10.0.2.10,10.0.2.11,10.0.2.20,10.0.3.1"
export NO_PROXY="$no_proxy"
