import amqp, { type Channel, type ConsumeMessage } from 'amqplib'

export interface ConsumerBinding {
  exchange: string
  routingKey: string
}

export interface GenericConsumerOptions<T> {
  queue: string
  deadLetterExchange: string
  bindings: ConsumerBinding[]
  prefetch: number
  decode(message: ConsumeMessage): T
  handle(value: T): Promise<void>
}

export class RabbitConsumer<T> {
  constructor(
    private readonly urls: string[],
    private readonly options: GenericConsumerOptions<T>,
  ) {
    if (urls.length === 0) throw new Error('rabbitmq: no AMQP URL configured')
  }

  async run(): Promise<never> {
    let delay = 500
    let next = 0
    for (;;) {
      try {
        await this.consumeOnce(this.urls[next % this.urls.length]!)
        delay = 500
      } catch (error) {
        console.error(`RabbitMQ consumer stopped: ${String(error)}`)
        next += 1
        await new Promise((resolve) => setTimeout(resolve, delay))
        delay = Math.min(delay * 2, 5000)
      }
    }
  }

  private async consumeOnce(url: string): Promise<void> {
    const connection = await amqp.connect(url)
    try {
      const channel = await connection.createChannel()
      await declareTopology(channel, this.options)
      await channel.prefetch(this.options.prefetch)
      await channel.consume(this.options.queue, (message) => {
        if (message) void this.process(channel, message)
      })
      await new Promise<void>((_, reject) => {
        connection.on('error', reject)
        connection.on('close', () => reject(new Error('RabbitMQ connection closed')))
      })
    } finally {
      await connection.close().catch(() => undefined)
    }
  }

  private async process(channel: Channel, message: ConsumeMessage): Promise<void> {
    try {
      const value = this.options.decode(message)
      await this.options.handle(value)
      channel.ack(message)
    } catch (error) {
      console.error(`event processing failed: ${String(error)}`)
      channel.nack(message, false, false)
    }
  }
}

async function declareTopology(
  channel: Channel,
  options: GenericConsumerOptions<unknown>,
): Promise<void> {
  await channel.assertExchange(options.deadLetterExchange, 'fanout', { durable: true })
  await channel.assertQueue(`${options.queue}.dlq`, {
    durable: true,
    arguments: { 'x-queue-type': 'quorum' },
  })
  await channel.bindQueue(`${options.queue}.dlq`, options.deadLetterExchange, '')
  await channel.assertQueue(options.queue, {
    durable: true,
    arguments: {
      'x-dead-letter-exchange': options.deadLetterExchange,
      'x-queue-type': 'quorum',
    },
  })

  for (const binding of options.bindings) {
    await channel.assertExchange(binding.exchange, 'topic', { durable: true })
    await channel.bindQueue(options.queue, binding.exchange, binding.routingKey)
  }
}
