import requests
from django.conf import settings


def shopify_rma_api_single(ACCESS_TOKEN, SHOP_NAME, API_VERSION, return_id):


    headers = {
        "Content-Type": "application/json",
        "X-Shopify-Access-Token": ACCESS_TOKEN,
    }

    url = f"https://{SHOP_NAME}/admin/api/{API_VERSION}/graphql.json"

    query = """
    query FetchReturnRequestByOrder($returnId: ID!) {
      return(id: $returnId) {
        id
        name
        status
        totalQuantity
        returnShippingFees {
            amountSet {
                shopMoney {
                    amount
                    currencyCode
                }
            }
        }
        order {
          id
          name
          customer {
            id
            email
            displayName
          }
          currencyCode
          createdAt
          updatedAt
          closedAt
          returnStatus
          transactions {
            id
            gateway
            kind
            paymentId
            paymentMethod
            processedAt
          }
        }
        returnLineItems(first: 50) {
            edges {
                node {
                    customerNote
                    id
                    quantity
                    returnReason
                    returnReasonNote
                    ... on ReturnLineItem {
                        id
                        returnReason
                        restockingFee {
                            amountSet {
                                shopMoney {
                                    amount
                                    currencyCode
                                }
                            }
                        }
                        fulfillmentLineItem { lineItem { id sku name } }
                    }
                }
            }
        }
        refunds(first: 50) {
            edges {
                node {
                    id
                    createdAt
                    updatedAt
                    totalRefundedSet {
                        shopMoney {
                            amount
                            currencyCode
                        }
                    }
                    refundLineItems(first: 50) {
                        edges {
                            node {
                                lineItem {
                                    id
                                    name
                                    sku
                                    quantity
                                }
                                quantity
                                subtotalSet {
                                    shopMoney {
                                        amount
                                        currencyCode
                                    }
                                }
                            }
                        }
                    }
                }
            }
        }
      }
    }
    """

    variables = {
        "returnId": return_id
    }

    response = requests.post(url, headers=headers, json={"query": query, "variables": variables})
    output = response.json()
    # print(f"Response from Shopify Return API: {output}")
    return output
