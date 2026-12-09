cmake_minimum_required(VERSION 3.28)
project(gateway_visa)

set(CMAKE_CXX_STANDARD 17)
set(CMAKE_CXX_STANDARD_REQUIRED ON)

# --- Dependências ---
include(FetchContent)

# OpenSSL
find_package(OpenSSL REQUIRED)

# Spdlog
FetchContent_Declare(
        spdlog
        GIT_REPOSITORY https://github.com/gabime/spdlog.git
        GIT_TAG v1.9.2
)
FetchContent_MakeAvailable(spdlog)

# Asio (via FetchContent)
FetchContent_Declare(
    asio
    GIT_REPOSITORY https://github.com/chriskohlhoff/asio.git
    GIT_TAG asio-1-28-0 # Usando uma tag estável
)
FetchContent_MakeAvailable(asio)

# nlohmann_json
FetchContent_Declare(
    nlohmann_json
    GIT_REPOSITORY https://github.com/nlohmann/json.git
    GIT_TAG v3.10.5
)
FetchContent_MakeAvailable(nlohmann_json)


# libpqxx
find_package(PostgreSQL REQUIRED)
FetchContent_Declare(
        libpqxx
        GIT_REPOSITORY https://github.com/jtv/libpqxx.git
        GIT_TAG 7.9.1
)
FetchContent_MakeAvailable(libpqxx)

# Boost
find_package(Boost REQUIRED)


# --- Executável Principal ---
add_executable(gateway_visa
        src/main.cpp
        src/common/logger.cpp
        src/config/config_manager.cpp
        src/network/tcp_server.cpp
        src/network/session.cpp
        src/iso8583/iso_parser.cpp
        src/iso8583/iso_builder.cpp
        src/iso8583/iso_message.cpp
        src/iso8583/bitmap.cpp
        src/iso8583/field.cpp
        src/switch/router.cpp
        src/switch/transaction_manager.cpp
        src/switch/circuit_breaker.cpp
        src/issuer/issuer_service.cpp
        src/issuer/reversal_key.cpp
        src/metrics/metrics_registry.cpp
        src/persistence/transaction_repository.cpp
        src/mapper/iso_to_json.cpp
        src/mapper/json_to_iso.cpp
        src/security/hsm.cpp
        src/security/crypto.cpp
        src/security/pin_block.cpp
        src/security/tokenization.cpp
        src/security/hsm_service.cpp
        src/database/database_manager.cpp
        src/security/soft_hsm.cpp
    src/lockfree/boost_lockfree_queue.cpp
    src/lockfree/global_lockfree.cpp
    src/network/session_registry.cpp
)

# --- Diretórios de Inclusão ---
target_include_directories(gateway_visa PRIVATE
        ${CMAKE_CURRENT_SOURCE_DIR}/src
        ${asio_SOURCE_DIR}/asio/include
        ${nlohmann_json_SOURCE_DIR}/include
        ${PostgreSQL_INCLUDE_DIRS}
        ${libpqxx_SOURCE_DIR}/include
        ${spdlog_SOURCE_DIR}/include
    ${Boost_INCLUDE_DIRS}
)

# --- Linkagem das Dependências ---
target_link_libraries(gateway_visa PRIVATE
        # Spdlog
        spdlog::spdlog


        # libpqxx & libpq
        pqxx
        ${PostgreSQL_LIBRARIES}

        # OpenSSL
        OpenSSL::SSL
        OpenSSL::Crypto
)

# --- Testes (ctest) ---
enable_testing()
add_executable(test_config_path test/test_config_path.cpp)
target_include_directories(test_config_path PRIVATE src)
add_test(NAME config_path COMMAND test_config_path)

add_executable(test_iso_response test/test_iso_response.cpp src/iso8583/iso_builder.cpp src/iso8583/iso_message.cpp)
target_include_directories(test_iso_response PRIVATE src)
add_test(NAME iso_response COMMAND test_iso_response)

# Estorno casado com a venda: chave da venda original (DE 90 / SAF) e DE 90 na mensagem (FIN-17 / SIM-02)
add_executable(test_reversal test/test_reversal.cpp src/issuer/reversal_key.cpp src/iso8583/iso_builder.cpp
        src/iso8583/iso_message.cpp src/iso8583/iso_parser.cpp src/iso8583/bitmap.cpp src/iso8583/field.cpp src/common/logger.cpp)
target_include_directories(test_reversal PRIVATE src)
target_link_libraries(test_reversal PRIVATE spdlog::spdlog)
add_test(NAME reversal COMMAND test_reversal)

# Autorização 0100 (SIM-01): lê os bytes que o switch manda (DE 3, 7, 14, 18, 22 n4, 25, 42, 43, 55) e responde 0110
add_executable(test_authorization_0100 test/test_authorization_0100.cpp src/iso8583/iso_builder.cpp
        src/iso8583/iso_message.cpp src/iso8583/iso_parser.cpp src/iso8583/bitmap.cpp src/iso8583/field.cpp src/common/logger.cpp)
target_include_directories(test_authorization_0100 PRIVATE src)
target_link_libraries(test_authorization_0100 PRIVATE spdlog::spdlog)
add_test(NAME authorization_0100 COMMAND test_authorization_0100)
